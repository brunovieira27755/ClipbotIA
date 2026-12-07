"""Clean split-pane composition (4.3.6): crop/focus before neutral padding.

No duplicated, stretched, or blurred frames. The analysis is deliberately
conservative: it estimates image *activity*, not the semantic meaning of
an in-game event. Refuses aggressive crops of typical landscape HUD footage
in balanced mode. Does not edit, replace or decode the source on disk.
"""
from __future__ import annotations

from pathlib import Path
import math

MODES = ('seguro', 'equilibrado', 'imersivo')
NEUTRAL = '0x101418'


def _clamp(number, minimum, maximum):
    return max(minimum, min(maximum, number))


def _focus_from_samples(path, start, duration, region=None, face=False):
    """Return approximate normalized focus and evidence count, or centered fallback.

    OpenCV is optional for the neutral/crop renderer. Up to 12 small gray
    samples are decoded; the operation is bounded independently of clip length.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return (.5, .5, 'center_no_opencv', 0)
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        return (.5, .5, 'center_unreadable', 0)
    positions = [max(0.0, float(start) + min(float(duration), 0.25 + n * max(0.3, float(duration) / 11)))
                 for n in range(11)]
    centers = []
    face_hits = 0
    previous = None
    detector = None
    if face:
        try:
            detector = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
            if detector.empty(): detector = None
        except (OSError, AttributeError):
            detector = None
    try:
        for pos in positions:
            capture.set(cv2.CAP_PROP_POS_MSEC, 1000 * pos)
            ok, frame = capture.read()
            if not ok: continue
            if region is not None:
                x,y,w,h = [int(region[k]) for k in ('x','y','w','h')]
                if x<0 or y<0 or w<1 or h<1 or x+w>frame.shape[1] or y+h>frame.shape[0]:
                    return (.5, .5, 'center_invalid_region', 0)
                frame = frame[y:y+h, x:x+w]
            if detector is not None:
                grayface = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                scale = min(1.0, 360 / max(frame.shape[:2]))
                small = cv2.resize(grayface, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                faces = detector.detectMultiScale(small, 1.12, 4, minSize=(18,18))
                if len(faces):
                    facebox = max(faces, key=lambda f:f[2]*f[3])
                    fx,fy,fw,fh = facebox
                    centers.append((_clamp((fx+fw/2)/small.shape[1],.1,.9),
                                    _clamp((fy+fh*.58)/small.shape[0],.1,.9)))
                    face_hits += 1
                    continue
            frame = cv2.resize(frame, (160,90), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if previous is not None:
                movement = cv2.absdiff(gray, previous).astype('float32')
                movement = cv2.GaussianBlur(movement, (7,7), 0)
                # Reject global panning / lighting changes, favor localized action.
                background = float(np.percentile(movement, 62))
                signal = np.maximum(0, movement-background)
                signal[:6,:] = 0; signal[-6:,:] = 0
                signal[:,:9] = 0; signal[:,-9:] = 0
                total=float(signal.sum())
                if total>1100:
                    yy,xx=np.indices(signal.shape)
                    x=float((signal*xx).sum()/total)/160
                    y=float((signal*yy).sum()/total)/90
                    # A sparse moving HUD element cannot drag the framing far.
                    if abs(x-.5)<.30 and abs(y-.5)<.30:
                        centers.append((x,y))
            previous = gray
    finally:
        capture.release()
    if len(centers)<3:
        return (.5,.5,'center_low_evidence',len(centers))
    xs=sorted(p[0] for p in centers)
    ys=sorted(p[1] for p in centers)
    focus_x=float(xs[len(xs)//2]);focus_y=float(ys[len(ys)//2])
    # Dead-zone stops random shifts when action is already near the middle.
    if abs(focus_x-.5)<.06: focus_x=.5
    if abs(focus_y-.5)<.06: focus_y=.5
    return (_clamp(focus_x,.32,.68),_clamp(focus_y,.32,.68),
            'sampled_face' if face_hits>=3 else 'sampled_activity',len(centers))


def pane_plan(path, dst_w, dst_h, *, mode='equilibrado', start=0.0, duration=6.0,
              region=None, face=False):
    """Decide once per clip whether to crop or preserve the entire pane.

    A strict landscape loss limit guards unknown HUD; manual `imersivo`
    can allow more crop. No fake claim of detecting or reading the HUD.
    """
    if mode not in MODES:
        raise ValueError('Modo de composição inválido: '+str(mode))
    if dst_w<=0 or dst_h<=0:
        raise ValueError('Painel com dimensões inválidas')
    from .quality import probe_source
    video=probe_source(path)
    source_w=int(video['display_width']);source_h=int(video['display_height'])
    if region is not None:
        x,y,w,h=(int(region[k]) for k in ('x','y','w','h'))
        if x<0 or y<0 or w<1 or h<1 or x+w>source_w or y+h>source_h:
            raise ValueError('Região de enquadramento fora da fonte')
        source_w=w;source_h=h
    src_ratio=source_w/source_h
    dst_ratio=dst_w/dst_h
    visible=min(src_ratio/dst_ratio,dst_ratio/src_ratio)
    loss=max(0.0,1-visible)
    # Conservative by default, especially for landscape gameplay with edge HUDs.
    if mode=='seguro':
        method='contain_neutral'
    elif mode=='equilibrado':
        limit=.34 if src_ratio>=1.30 else .55
        method='crop_focus' if loss<=limit else 'contain_neutral'
    else:
        limit=.58 if src_ratio>=1.30 else .68
        method='crop_focus' if loss<=limit else 'contain_neutral'
    if method=='crop_focus' and loss>.0001:
        center_x,center_y,evidence,num=_focus_from_samples(path,start,duration,region=region,face=face)
    else:
        center_x,center_y,evidence,num=(.5,.5,'center_or_preserved',0)
    # A crop's coordinate is the available pan amount, not the focus itself.
    if src_ratio > dst_ratio:
        fraction=dst_ratio/src_ratio
        shift_x=_clamp((center_x-fraction*.5)/max(1.e-5,1-fraction),0,1)
        shift_y=.5
    elif src_ratio < dst_ratio:
        fraction=src_ratio/dst_ratio
        shift_y=_clamp((center_y-fraction*.5)/max(1.e-5,1-fraction),0,1)
        shift_x=.5
    else:
        shift_x=shift_y=.5
    return {
        'method':method, 'mode':mode, 'focus_x':round(center_x,4),
        'focus_y':round(center_y,4),'crop_shift_x':round(shift_x,4),
        'crop_shift_y':round(shift_y,4),'crop_loss_fraction':round(loss,4),
        'evidence':evidence,'samples_with_focus':num,
        'neutral_padding':method=='contain_neutral', 'blur':False,
        'hud_safety':'conservative_aspect_guard' if src_ratio>=1.30 and method=='contain_neutral' else 'not_verified',
    }


def pane_filter(input_label, output_label, dst_w, dst_h, fps, plan):
    """Create a *single* clean FFmpeg pane. No blurred background layer."""
    start=(f'{input_label}fps={fps},setpts=PTS-STARTPTS,setsar=1,')
    if plan['method']=='contain_neutral':
        return (start+f'scale={dst_w}:{dst_h}:force_original_aspect_ratio=decrease:flags=lanczos,'
                f'pad={dst_w}:{dst_h}:(ow-iw)/2:(oh-ih)/2:color={NEUTRAL},'
                f'format=yuv420p[{output_label}]')
    x=plan['crop_shift_x'];y=plan['crop_shift_y']
    return (start+f'scale={dst_w}:{dst_h}:force_original_aspect_ratio=increase:flags=lanczos,'
            f'crop={dst_w}:{dst_h}:x=(iw-ow)*{x:.4f}:y=(ih-oh)*{y:.4f},'
            f'setsar=1,format=yuv420p[{output_label}]')
