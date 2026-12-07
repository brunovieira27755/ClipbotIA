"""CPU Smart Face: conservative in-shot tracking and bounded portrait camera motion.

Mouth motion is a visual cue, not speaker diarization. Uncertain or overlapping
motion prefers a two-shot instead of assigning anyone a speaking turn.
"""
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

SAMPLE_FPS = 6
OUTPUT_FPS = 30
_SCENE_SCORE = .38
_MATCH_GRACE = SAMPLE_FPS
_MISSING_HOLD = 5  # ~0.8 s
_TURN_CONFIRM = 5  # ~0.8 s of consistent visual evidence
_TWO_SHOT_CONFIRM = 4


@dataclass(frozen=True)
class Face:
    x: float
    y: float
    w: float
    h: float
    mouth: object = None
    upper: object = None

    @property
    def area(self):
        return self.w * self.h


@dataclass
class Track:
    face: Face
    seen: int = 1
    missed: int = 0
    motion: float = 0.0


@dataclass(frozen=True)
class FacePlan:
    # Shot boundaries are from the original frame rate. Facial-analysis timestamps
    # within each shot are from the cheaper, six-samples-per-second stream.
    shots: list
    aspect: float
    length: float


def _motion_score(before, after):
    if before.mouth is None or after.mouth is None or before.upper is None or after.upper is None:
        return 0.0
    if (abs(before.x - after.x) > .20 * after.w or
            abs(before.y - after.y) > .20 * after.h or
            not .84 <= after.area / max(before.area, .0001) <= 1.20):
        return 0.0  # detection drift/head motion can look like speech
    mouth = abs(after.mouth - before.mouth).mean()
    upper = abs(after.upper - before.upper).mean()
    return max(0.0, float(mouth - .85 * upper))


def _associate(tracks, faces):
    choices = []
    for key, track in tracks.items():
        old = track.face
        for idx, face in enumerate(faces):
            size = max(.65 * (face.w + old.w), .065)
            x = (face.x - old.x) / size
            y = (face.y - old.y) / max(.75 * (face.h + old.h), .08)
            d = math.hypot(x, y)
            if d <= 1 and .40 <= face.area / old.area <= 2.50:
                choices.append((d, key, idx))
    used_tracks, used_faces = set(), set()
    for _, key, idx in sorted(choices):
        if key in used_tracks or idx in used_faces:
            continue
        track, face = tracks[key], faces[idx]
        track.motion = (.55 * track.motion + .45 * _motion_score(track.face, face)
                        if not track.missed else 0.0)
        track.face = face
        track.seen = track.seen + 1 if not track.missed else 1
        track.missed = 0
        used_tracks.add(key)
        used_faces.add(idx)
    for key in tracks.keys() - used_tracks:
        tracks[key].missed += 1
        tracks[key].motion *= .55
    next_id = max(tracks, default=0) + 1
    tracks = {k: t for k, t in tracks.items() if t.missed <= _MATCH_GRACE}
    for idx, face in enumerate(faces):
        if idx not in used_faces:
            tracks[next_id] = Track(face)
            next_id += 1
    return tracks


def _shot_targets(frames):
    """Choose zero (full frame), one, or two visible subjects for each sample."""
    tracks = {}
    active = candidate = None
    candidate_count = missing = pair_count = pair_missing = uncertain = 0
    confirmed = False
    previous = ()
    for _, faces in frames:
        tracks = _associate(tracks, faces)
        visible = {k: t for k, t in tracks.items() if not t.missed and t.seen >= 2}
        nearby = sorted(visible, key=lambda k: visible[k].face.area, reverse=True)
        pair = nearby[:2]
        if len(pair) == 2:
            first, second = (visible[k].face for k in pair)
            if second.area < first.area * .35 or abs(second.x - first.x) < .75 * max(first.w, second.w):
                pair = pair[:1]
        if len(pair) == 2:
            pair_count += 1
            pair_missing = 0
        else:
            pair_count = 0
            pair_missing += 1

        if not visible:
            missing += 1
            candidate = None
            candidate_count = 0
            if missing > _MISSING_HOLD:
                active, previous, confirmed = None, (), False
            yield previous
            continue
        missing = 0

        if len(pair) == 2:
            rank = sorted(pair, key=lambda k: visible[k].motion, reverse=True)
            top, runner_up = (visible[k].motion for k in rank)
            # Ambiguous simultaneous mouth motion should not trigger ping-pong.
            proposed = rank[0] if top >= .035 and top >= runner_up * 1.65 + .01 else None
            if proposed is not None:
                candidate_count = candidate_count + 1 if candidate == proposed else 1
                candidate = proposed
                uncertain = 0
            else:
                candidate, candidate_count = None, 0
                uncertain += 1
            if candidate_count >= _TURN_CONFIRM:
                active, confirmed = candidate, True
                previous = (visible[active].face,)
            elif pair_count >= _TWO_SHOT_CONFIRM and (not confirmed or uncertain > _MISSING_HOLD):
                previous = tuple(visible[k].face for k in pair)
            elif len(previous) == 2:
                previous = tuple(visible[k].face for k in pair)
            elif active in visible:
                previous = (visible[active].face,)
            elif active in tracks and tracks[active].missed <= _MISSING_HOLD:
                yield previous
                continue
            elif nearby:
                active, confirmed = nearby[0], False
                previous = (visible[active].face,)
        else:
            candidate, candidate_count, uncertain = None, 0, 0
            if len(previous) == 2 and pair_missing <= _MISSING_HOLD:
                yield previous
                continue
            if active in visible:
                previous = (visible[active].face,)
            elif active in tracks and tracks[active].missed <= _MISSING_HOLD:
                yield previous
                continue
            else:
                active, confirmed = nearby[0], False
                previous = (visible[active].face,)
        yield previous


def _make_patch(gray, region):
    import cv2
    x, y, w, h = region
    if w < 4 or h < 4:
        return None
    p = cv2.resize(gray[y:y+h, x:x+w], (20, 12), interpolation=cv2.INTER_AREA).astype("float32") / 255
    return p - p.mean()


def _detect(frame, detectors):
    import cv2
    height, width = frame.shape
    normalized = cv2.equalizeHist(frame)
    boxes = []
    for detector in detectors:
        boxes = detector.detectMultiScale(normalized, 1.12, 5, minSize=(20, 20))
        if len(boxes):
            break
    faces = []
    for x, y, w, h in sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)[:5]:
        mouth = _make_patch(frame, (x + int(w*.20), y + int(h*.59), int(w*.60), int(h*.28)))
        upper = _make_patch(frame, (x + int(w*.20), y + int(h*.24), int(w*.60), int(h*.28)))
        faces.append(Face((x + w / 2) / width, (y + h / 2) / height, w / width, h / height, mouth, upper))
    return faces


def _scene_cuts(path, length):
    result = []
    ts = None
    if not path.exists():
        return result
    for line in path.read_text("ascii").splitlines():
        if "pts_time:" in line:
            ts = float(line.rsplit("pts_time:", 1)[-1])
        if line.startswith("lavfi.scene_score=") and ts is not None:
            if .015 < ts < length and float(line.split("=", 1)[-1]) >= _SCENE_SCORE:
                if not result or ts - result[-1] > .025:
                    result.append(ts)
    return result


def face_positions(source, start, length, folder):
    import cv2

    folder = Path(folder).resolve()
    cv2.setNumThreads(2)
    detectors = []
    for name in ("frontalface_alt2", "frontalface_default"):
        model = Path(cv2.data.haarcascades) / f"haarcascade_{name}.xml"
        storage = cv2.FileStorage(model.read_text("utf-8"), cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY)
        detector = cv2.CascadeClassifier()
        loaded = detector.read(storage.getFirstTopLevelNode())
        storage.release()
        if not loaded:
            raise RuntimeError("Detector de rostos indisponível")
        detectors.append(detector)

    scan = subprocess.run([
        "ffmpeg", "-hide_banner", "-v", "info", "-nostdin", "-threads", "2", "-ss", str(start),
        "-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(Path(source).resolve()),
        "-t", str(length), "-map", "0:V:0", "-an",
        "-vf", ("scale=480:480:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                "select='gte(scene,0)',metadata=mode=print:key=lavfi.scene_score:file=scene.txt,"
                f"fps=fps={SAMPLE_FPS}:start_time=0:round=up,showinfo=checksum=0"),
        "-threads", "1", "-q:v", "4", "sample-%04d.jpg",
    ], cwd=folder, check=True, capture_output=True, timeout=180)
    cuts = _scene_cuts(folder / "scene.txt", length)
    shots = [(0., [])] + [(cut, []) for cut in cuts]
    match = re.search(rb"sar:(\d+)/(\d+)\s+s:(\d+)x(\d+)", scan.stderr)
    aspect = None
    if match:
        num, den, width, height = map(int, match.groups())
        aspect = width / height * (num / den if num and den else 1)
    shot = 0
    for idx, sample in enumerate(sorted(folder.glob("sample-*.jpg"))):
        gray = cv2.imread(str(sample), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise RuntimeError("Falha na leitura da amostra do vídeo")
        if aspect is None:
            height, width = gray.shape
            aspect = width / height
        t = idx / SAMPLE_FPS
        while shot < len(cuts) and t + 1e-6 >= cuts[shot]:
            shot += 1
        shots[shot][1].append((t, _detect(gray, detectors)))
    if aspect is None:
        raise RuntimeError("O vídeo não contém quadros legíveis no intervalo")
    return FacePlan(shots, aspect, length)


def _clamp(value, lo, hi):
    return min(hi, max(lo, value))


def _geometry(faces, aspect, ratio):
    """Map the padded canvas to a stable, aspect-correct camera rectangle."""
    sx = min(1., aspect / ratio)
    sy = min(1., ratio / aspect)
    tight = max(.125, min(sx, sy))
    if not faces:
        return (0., 0., 1.)
    if len(faces) == 1:
        f = faces[0]
        px, py = .5 + (f.x - .5)*sx, .5 + (f.y - .5 - .07*f.h)*sy
        frac = min(1., max(tight, f.w*sx * 1.58, f.h*sy * 1.75))
        anchor = .39
    else:
        lo = min(f.x - .73*f.w for f in faces)
        hi = max(f.x + .73*f.w for f in faces)
        top = min(f.y - .70*f.h for f in faces)
        bottom = max(f.y + .80*f.h for f in faces)
        px, py = .5 + ((lo + hi)/2 - .5)*sx, .5 + ((top + bottom)/2 - .5)*sy
        frac = min(1., max(tight, (hi-lo)*sx*1.06, (bottom-top)*sy*1.18))
        anchor = .42

    # A portrait crop stays inside the picture where possible. As it goes
    # wider than the source on an axis, center the real picture in the pad.
    def origin(center, coverage, framing_anchor):
        if frac >= coverage:
            return (1 - frac) / 2
        pad = (1 - coverage) / 2
        return _clamp(center - frac*framing_anchor, pad, pad+coverage-frac)
    return origin(px, sx, .5), origin(py, sy, anchor), frac


def _step(state, wanted, dt):
    # Deadband and a speed bound apply after the subject selection. Using a
    # continuous in-shot path prevents sharp crop jumps and scale pumping.
    gain = 1 - math.exp(-dt / .40)
    result = []
    for index, (old, goal) in enumerate(zip(state, wanted)):
        frame_size = max(state[2], wanted[2])
        band = (.025 if index < 2 else .035)*frame_size
        delta = goal - old
        if abs(delta) <= band:
            result.append(old)
        else:
            step = math.copysign((abs(delta)-band/2)*gain, delta)
            speed = (.52 if index == 2 else .42) * max(.38, frame_size)
            result.append(old + _clamp(step, -speed*dt, speed*dt))
    x, y, f = result
    return _clamp(x, 0, 1-f), _clamp(y, 0, 1-f), f


def _camera_segments(plan, ratio):
    output = []
    for index, (cut, frames) in enumerate(plan.shots):
        stop = plan.shots[index+1][0] if index+1 < len(plan.shots) else plan.length
        # A few look-ahead frames only initialize the new shot: never smooth
        # the prior shot into this one, and never cross the original cut.
        subjects = list(_shot_targets(frames))
        opening = subjects[:_TWO_SHOT_CONFIRM+1]
        initial = next((f for f in opening if len(f) == 2),
                       next((f for f in opening[:3] if f), ()))
        state = _geometry(initial, plan.aspect, ratio)
        prev_ts = cut
        for (ts, _), target in zip(frames, subjects):
            ts = min(ts, stop)
            if ts > prev_ts:
                opening_hold = (len(initial) > len(target) and ts-cut < .70)
                wanted = _geometry(initial if opening_hold else target, plan.aspect, ratio)
                changed = _step(state, wanted, ts-prev_ts)
                output.append((prev_ts, ts, state, changed))
                state, prev_ts = changed, ts
        if stop > prev_ts:
            output.append((prev_ts, stop, state, state))
    return output


def _curve(segments, axis):
    parts = []
    for start, end, orig, dest in segments:
        a, b = round(orig[axis], 5), round(dest[axis], 5)
        if a == b and parts and parts[-1][2] == parts[-1][3] == a:
            old, _, _, _ = parts[-1]
            parts[-1] = old, end, a, a
        else:
            parts.append((start, end, a, b))

    def expr(rows):
        if len(rows) == 1:
            start, end, a, b = rows[0]
            return f"{a:g}" if a == b else f"{a:g}+({(b-a)/(end-start):.6f})*(ot-{start:.6f})"
        mid = len(rows)//2
        return f"if(lt(ot,{rows[mid][0]:.6f}),{expr(rows[:mid])},{expr(rows[mid:])})"

    return expr(parts)


def smart_face_filter(plan, height, fps):
    """Fixed output size/FPS, including while the camera zooms out or pans."""
    ratio = 1080 / height
    samples = _camera_segments(plan, ratio)
    if not samples:
        raise RuntimeError("O plano de câmera está vazio")
    initial = samples[0][2]
    if initial == (0., 0., 1.) and all(a == b == initial for _, _, a, b in samples):
        # The original shot is already safe (often it is already vertical).
        # A static contain avoids zoompan's resampling overhead altogether.
        # reset_sar isn't available on the oldest worker FFmpeg, so fit against
        # the input SAR explicitly instead of changing anamorphic proportions.
        return (f"scale=w='max(2,trunc(min(1080,{height}*dar)/2)*2)':"
                f"h='max(2,trunc(min({height},1080/dar)/2)*2)':flags=lanczos,"
                f"setsar=1,pad=1080:{height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p")
    x, y, f = (_curve(samples, i) for i in range(3))
    # Guard the padded working frame against unusual high-resolution inputs,
    # without scaling up small sources or shrinking an ordinary UHD original.
    pw, ph = f"max(iw,ih*{ratio}/sar)", f"max(ih,iw*sar/{ratio})"
    bound = f"min(1,min(7200/max({pw},{ph}),sqrt(26400000/({pw}*{ph}))))"
    return (f"scale=w='max(2,trunc(iw*{bound}/2)*2)':"
            f"h='max(2,trunc(ih*{bound}/2)*2)':flags=lanczos,format=yuv420p,"
            f"pad=w='max(iw,trunc(ih*{ratio}/sar/2+0.5)*2)':"
            f"h='max(ih,trunc(iw*sar/{ratio}/2+0.5)*2)':x='(ow-iw)/2':y='(oh-ih)/2':color=black,"
            f"zoompan=z='1/clip({f},0.125,1)':x='iw*clip({x},0,1-1/zoom)':"
            f"y='ih*clip({y},0,1-1/zoom)':s=1080x{height}:d=1:fps={fps},setsar=1,format=yuv420p")


def write_camera(points, length, destination):
    """Retain the fixed-size crop command format for older callers and tests."""
    current = points[0][0]
    last_expression = None
    commands = []
    for frame in range(max(1, math.ceil(length * OUTPUT_FPS))):
        time = frame / OUTPUT_FPS
        index = min(int(time * 4), len(points) - 1)
        target, cut = points[index]
        if cut and (frame - 1) * 4 // OUTPUT_FPS < index:
            current = target
        else:
            current = tuple(a + (b - a) * 0.17 if abs(b - a) > 0.002 else a
                            for a, b in zip(current, target))
        x, y, anchor = current
        expression = f"crop@face x iw*{x:.5f}-ow*0.5, crop@face y ih*{y:.5f}-oh*{anchor:.5f}"
        if expression != last_expression:
            commands.append(f"{time:.6f} {expression};")
            last_expression = expression
    Path(destination).write_text("\n".join(commands), encoding="ascii")
