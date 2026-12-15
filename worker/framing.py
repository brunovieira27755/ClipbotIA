"""Track the visible face on small samples and pan the full-resolution crop."""
import math
import subprocess
from pathlib import Path

SAMPLE_FPS = 4
OUTPUT_FPS = 30
# Ignore tiny Haar bbox jitter and limit pans; real scene cuts still snap.
_DEADBAND = .012
_MAX_PAN_PER_SECOND = .68



def face_positions(source, start, length, folder, *, framing_stats=None):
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


def write_camera(points, length, destination):
    """Interpolate camera positions per output frame; snap only at a scene cut."""
    current = points[0][0]
    last_expression = None
    commands = []
    for frame in range(max(1, math.ceil(length * OUTPUT_FPS))):
        time = frame / OUTPUT_FPS
        index = min(int(time * SAMPLE_FPS), len(points) - 1)
        target, cut = points[index]
        if cut and (frame - 1) * SAMPLE_FPS // OUTPUT_FPS < index:
            current = target
        else:
            limit = _MAX_PAN_PER_SECOND / OUTPUT_FPS
            current = tuple(a + max(-limit, min(limit, (b - a) * .13))
                            if abs(b - a) > _DEADBAND else a
                            for a, b in zip(current, target))
        x, y, anchor = current
        expression = f"crop@face x iw*{x:.5f}-ow*0.5, crop@face y ih*{y:.5f}-oh*{anchor:.5f}"
        if expression != last_expression:
            commands.append(f"{time:.6f} {expression};")
            last_expression = expression
    Path(destination).write_text("\n".join(commands), encoding="ascii")
