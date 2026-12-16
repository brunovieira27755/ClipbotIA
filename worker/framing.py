"""Track the visible face on small samples and pan the full-resolution crop."""
import math
import subprocess
from itertools import groupby
from pathlib import Path

SAMPLE_FPS = 4
OUTPUT_FPS = 30
# Ignore tiny Haar bbox jitter and limit pans; real scene cuts still snap.
_DEADBAND = .012
_MAX_PAN_PER_SECOND = .68
MAX_EDITORIAL_ZOOM = 1.09
_REACQUIRE_SAMPLES = 3
_RELIABLE_MOVE = .16
_MAX_UNSEEN_SAMPLES = 6


def _stabilized_points(observations):
    """Associate visible positions, not speaker identity. Reacquire with evidence.

    The first confirmed detection in a new shot may fill up to 0.5 s from
    *that* shot's sampled boundary. Never backfill across a detected cut.
    """
    points = []
    gaps = [False] * len(observations)
    shot_start = 0
    previous = candidate = None
    consistent = missing = 0
    for i, (faces, cut) in enumerate(observations):
        if cut:
            shot_start = i
            previous = candidate = None
            consistent = missing = 0
        target = None
        snap = bool(cut)
        nearby = min(faces, key=lambda face: math.dist(previous[:2], face[:2])) if previous and faces else None
        if nearby and math.dist(previous[:2], nearby[:2]) <= _RELIABLE_MOVE:
            target = nearby
            candidate = None
            consistent = missing = 0
        elif faces:
            best = max(faces, key=lambda face: face[2])
            consistent = consistent + 1 if candidate and math.dist(candidate[:2], best[:2]) <= _RELIABLE_MOVE else 1
            candidate = best
            missing += 1
            if consistent >= _REACQUIRE_SAMPLES:
                target = best
                if previous is None and i - shot_start < _REACQUIRE_SAMPLES:
                    anchor = (*target[:2], .40)
                    for j in range(shot_start, i):
                        points[j] = (anchor, points[j][1])
                # A jump to a different tracked subject is a discrete crop
                # change, not a pan through the excluded part of the source.
                snap = previous is not None or snap or i - shot_start >= _REACQUIRE_SAMPLES
                candidate = None
                consistent = missing = 0
        else:
            candidate = None
            consistent = 0
            missing += 1
        previous = target if target is not None else previous
        # Mark all samples in a sustained gap, even though the initial
        # provisional samples reuse the last useful crop.
        if missing == _MAX_UNSEEN_SAMPLES:
            gaps[i - missing + 1:i + 1] = [True] * missing
        elif missing > _MAX_UNSEEN_SAMPLES:
            gaps[i] = True
        points.append(((*previous[:2], .40) if previous else (.5, .5, .5), snap))
    return points, gaps


def neutral_crop_geometry(width, height, target_height=1920):
    """Pixel geometry before FFmpeg's even-dimension rounding, square SAR."""
    ratio = 1080 / target_height
    return min(width, height * ratio), min(height, width / ratio)


def even_crop_geometry(width, height, zoom):
    """Round inward crop to a larger even dimension, never past zoom budget."""
    return tuple(max(2, math.ceil(d / zoom / 2 - 1e-9) * 2)
                 for d in (width, height))


def guarded_podcast_crop_factor(stats, width, height):
    factor = podcast_crop_factor(stats)
    if factor == 1.:
        return factor
    raw = neutral_crop_geometry(width, height)
    neutral = tuple(max(2, int(d / 2) * 2) for d in raw)
    minimum = even_crop_geometry(*neutral, MAX_EDITORIAL_ZOOM)
    floor = max(required / d for required, d in zip(minimum, raw))
    # pane_filter serializes the factor with four decimals. Round upward.
    return min(1., math.ceil(max(factor, floor) * 10000 - 1e-9) / 10000)


def crop_zoom(width, height, factor=1.):
    """Largest actual axis multiplier including rounded tracked crop dimensions."""
    raw = neutral_crop_geometry(width, height)
    return max(max(2, int(d / 2) * 2) / max(2, int(d * factor / 2) * 2)
               for d in raw)



def face_positions(source, start, length, folder, *, framing_stats=None, tracking_stats=None):
    import cv2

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

    subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-ss", str(start),
        "-f", "mov", "-i", str(source), "-t", str(length), "-map", "0:V:0",
        "-vf", f"fps={SAMPLE_FPS},scale=480:480:force_original_aspect_ratio=decrease",
        "-threads", "1", "-q:v", "4", str(folder / "sample-%04d.jpg"),
    ], check=True, capture_output=True, timeout=180)
    points = []
    observations = []
    ambiguous = []
    previous = None
    previous_scene = None
    missed = 0
    for sample in sorted(folder.glob("sample-*.jpg")):
        gray = cv2.imread(str(sample), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise RuntimeError("Falha na leitura da amostra do vídeo")
        height, width = gray.shape
        scene = cv2.resize(gray, (48, 32))
        cut = previous_scene is not None and cv2.absdiff(scene, previous_scene).mean() > 52
        previous_scene = scene
        if cut or missed >= SAMPLE_FPS * 2:
            previous = None
        normalized = cv2.equalizeHist(gray)
        for detector in detectors:
            boxes = detector.detectMultiScale(normalized, 1.1, 4, minSize=(20, 20))
            if len(boxes):
                break
        faces = [((x + w / 2) / width, (y + h / 2) / height, w * h / (width * height))
                 for x, y, w, h in boxes]
        if framing_stats is not None:
            fitting_crop_w = min(width,height*9/16)
            fitting_crop_h = min(height,width*16/9)
            framing_stats.append(
                max(boxes[0][2]/fitting_crop_w,boxes[0][3]/fitting_crop_h)
                if len(boxes)==1 else None)
        if tracking_stats is not None:
            observations.append((faces, cut))
            ordered = sorted(faces, key=lambda face: -face[2])
            crop_w, _ = neutral_crop_geometry(width, height)
            ambiguous.append(len(ordered) > 1 and ordered[1][2] >= .60 * ordered[0][2]
                             and abs(ordered[1][0] - ordered[0][0]) * width > .75 * crop_w)
            continue
        if faces:
            def score(face):
                distance = math.dist(face[:2], previous[:2]) if previous else 0
                return math.sqrt(face[2]) - 0.65 * distance

            previous = max(faces, key=score)
            missed = 0
        else:
            missed += 1
        # Position of the eyes/face within the pane. A brief miss holds the camera.
        target = (*previous[:2], 0.40) if previous else (0.5, 0.5, 0.5)
        points.append((target, cut))
    if tracking_stats is not None:
        points, gaps = _stabilized_points(observations)
        offset = 0
        open_intervals = []
        for needs_wide, rows in groupby(zip(gaps, ambiguous), key=any):
            size = sum(1 for _ in rows)
            if needs_wide and size >= _MAX_UNSEEN_SAMPLES:
                open_intervals.append((offset / SAMPLE_FPS, min(length, (offset + size) / SAMPLE_FPS)))
            offset += size
        tracking_stats.update({
            "samples": len(points),
            "detected_samples": sum(bool(faces) for faces, _ in observations),
            "untracked_samples": sum(gaps),
            "multiple_face_samples": sum(len(faces) > 1 for faces, _ in observations),
            "open_intervals": open_intervals,
            "scene_times": [i / SAMPLE_FPS for i, (_, cut) in enumerate(observations) if cut],
        })
    if not points:
        raise RuntimeError("O vídeo não contém quadros legíveis no intervalo")
    return points


def podcast_crop_factor(stats):
    """About 8% closer only for a reliably detected, not already tight solo face."""
    if not stats:
        return 1.0
    seen = sorted(x for x in stats if x is not None)
    if len(seen)<4 or len(seen)/len(stats)<.80:
        return 1.0
    largest = seen[-1]
    return .925 if .18 <= seen[len(seen)//2] and largest <= .60 else 1.0


def write_camera(points, length, destination, *, fps=OUTPUT_FPS):
    """Interpolate camera positions per output frame; snap only at a scene cut."""
    current = points[0][0]
    last_expression = None
    commands = []
    for frame in range(max(1, math.ceil(length * fps))):
        time = frame / fps
        index = min(int(time * SAMPLE_FPS), len(points) - 1)
        target, cut = points[index]
        if cut and math.floor((frame - 1) * SAMPLE_FPS / fps) < index:
            current = target
        else:
            limit = _MAX_PAN_PER_SECOND / fps
            current = tuple(a + max(-limit, min(limit, (b - a) * .13))
                            if abs(b - a) > _DEADBAND else a
                            for a, b in zip(current, target))
        x, y, anchor = current
        expression = f"crop@face x iw*{x:.5f}-ow*0.5, crop@face y ih*{y:.5f}-oh*{anchor:.5f}"
        if expression != last_expression:
            timestamp = max(0., time - 1e-6) if fps != OUTPUT_FPS else time
            commands.append(f"{timestamp:.6f} {expression};")
            last_expression = expression
    Path(destination).write_text("\n".join(commands), encoding="ascii")
