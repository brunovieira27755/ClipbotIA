"""Smart Gameplay 4.2: CPU webcam discovery in a *source* screen recording.

Conservative heuristic, not a trained scene segmentation model. It seeks stable
face clusters near a corner and requires repeat detections. Ambiguity leads to
manual review, NOT to automatic rendering. No entire-video decode / frame cache.

Image references that are *already edited split-screen videos* are not accepted
as horizontal raw gameplay by this detector.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path


class WebcamReviewRequired(ValueError):
    """Auto webcam box uncertain. Supply a verified manual ROI."""


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    def as_crop(self):
        return f'crop={self.w}:{self.h}:{self.x}:{self.y}'

    @classmethod
    def parse(cls, raw):
        if isinstance(raw, cls):
            return raw
        if isinstance(raw, str):
            try:
                raw = [int(x.strip()) for x in raw.split(',')]
            except ValueError as exc:
                raise ValueError('Região manual deve ser x,y,largura,altura em pixels') from exc
        if len(raw) != 4:
            raise ValueError('Região manual deve ter quatro números: x,y,w,h')
        return cls(*(int(k) for k in raw))

    def validate(self, width, height):
        if (self.x < 0 or self.y < 0 or self.w < 64 or self.h < 64 or
            self.x + self.w > width or self.y + self.h > height):
            raise ValueError(f'Região fora do vídeo {width}x{height}: {asdict(self)}')
        # libx264 yuv420p, even dimensions simplify chroma and prevent rounding.
        if self.x % 2 or self.y % 2 or self.w % 2 or self.h % 2:
            raise ValueError('As coordenadas e dimensões da webcam devem ser pares (x,y,w,h).')
        return self


def _even(n):
    return int(n) // 2 * 2


def _clamp(n, low, high):
    return max(low, min(high, n))


def _iou(a: Rect, b: Rect):
    x = max(0, min(a.x+a.w,b.x+b.w)-max(a.x,b.x))
    y = max(0, min(a.y+a.h,b.y+b.h)-max(a.y,b.y))
    inter=x*y
    return inter/(a.w*a.h+b.w*b.h-inter) if inter else 0.0


def gameplay_region(frame_w: int, frame_h: int, webcam: Rect, bottom_w=1080, bottom_h=1152) -> Rect:
    """Find a large rectangle that excludes webcam pixels entirely.

    This avoids duplicating the face into the gameplay pane. It cannot restore
    obscured game pixels and may cut HUD at extreme aspect ratios.
    """
    webcam.validate(frame_w,frame_h)
    candidates = [
        (0,0, webcam.x,frame_h),
        (webcam.x+webcam.w,0,frame_w-webcam.x-webcam.w,frame_h),
        (0,0,frame_w,webcam.y),
        (0,webcam.y+webcam.h,frame_w,frame_h-webcam.y-webcam.h),
    ]
    target=bottom_w/bottom_h
    filtered=[]
    for x,y,w,h in candidates:
        x,y,w,h=map(_even,(x,y,w,h))
        if w<frame_w*.26 or h<frame_h*.28:continue
        rect=Rect(x,y,w,h)
        if _iou(rect,webcam)>0:continue
        area=w*h/(frame_w*frame_h)
        ratio=w/h
        ratio_cost=min(2.0,abs(math.log(ratio/target)))
        # Prefer central action and a generous area without hiding a camera in the game.
        center_x=x+w/2;center_y=y+h/2
        center_cost=abs(center_x-frame_w/2)/frame_w*.15 + abs(center_y-frame_h/2)/frame_h*.10
        score=area-0.16*ratio_cost-center_cost
        filtered.append((score,rect))
    if not filtered:
        raise WebcamReviewRequired('A webcam ocupa área demais; corrija a região ou escolha outro layout.')
    return max(filtered,key=lambda t:t[0])[1]


def _make_webcam_roi(face_x,face_y,face_w,face_h,width,height):
    """Conservative 16:9 webcam approximation from a persistent face.

    Face landmarks alone cannot recover the exact overlay borders. The box is
    therefore a *suggestion*, included in the report for manual inspection.
    """
    w=_even(_clamp(face_w*4.4, min(width*.15,210),width*.44))
    h=_even(_clamp(max(face_h*3.15, w/1.76), min(height*.18,132),height*.48))
    w=_even(min(w,width-2));h=_even(min(h,height-2))
    cx=face_x+face_w/2;cy=face_y+face_h/2
    # Prefer nearest on-screen corner when face is in the corresponding quadrant.
    corner_left=cx < width*.42
    corner_right=cx > width*.58
    corner_top=cy < height*.43
    corner_bottom=cy > height*.57
    if corner_left:x=0
    elif corner_right:x=width-w
    else:x=_clamp(cx-w/2,0,width-w)
    if corner_top:y=0
    elif corner_bottom:y=height-h
    else:y=_clamp(cy-h*.43,0,height-h)
    x=_even(x);y=_even(y)
    return Rect(int(x),int(y),int(w),int(h)).validate(width,height)


def _refine_rectangular_overlay(source, estimated: Rect, face, frame_w, frame_h, start, span):
    """Optional seam refinement for rectangular webcam overlays.

    Uses multiple time samples; if no strong persistent seam exists (rounded,
    borderless or transparent webcam), leave the geometry unchanged and warn.
    """
    import cv2
    import numpy as np
    fx,fy,fw,fh=face
    scale=min(1.,1280/max(frame_w,frame_h))
    ex=Rect(_even(estimated.x*scale),_even(estimated.y*scale),
            _even(estimated.w*scale),_even(estimated.h*scale))
    fx*=scale;fy*=scale;fw*=scale;fh*=scale
    full_w=round(frame_w*scale);full_h=round(frame_h*scale)
    xlo=max(round(fx+fw+fw*.25),round((ex.x+ex.w)*.73))
    xhi=min(full_w-4,round((ex.x+ex.w)*1.18))
    ylo=max(round(fy+fh+fh*.10),round((ex.y+ex.h)*.62))
    yhi=min(full_h-4,round((ex.y+ex.h)*1.16))
    if xhi-xlo<16 or yhi-ylo<16:return estimated,False
    cap=cv2.VideoCapture(str(source))
    rows=[];cols=[]
    try:
        for t in (start+span*.15,start+span*.5,start+span*.85):
            cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
            ok,frame=cap.read()
            if not ok:continue
            if scale<1:
                frame=cv2.resize(frame,(full_w,full_h),interpolation=cv2.INTER_AREA)
            gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY).astype(np.float32)
            xleft=max(2,ex.x+round(ex.w*.08));xright=min(full_w-2,ex.x+round(ex.w*.85))
            ytop=max(2,ex.y+round(ex.h*.08));ybottom=min(full_h-2,ex.y+round(ex.h*.65))
            if xright-xleft<30 or ybottom-ytop<30:continue
            rows.append([float(np.abs(gray[y+2,xleft:xright]-gray[y-2,xleft:xright]).mean()) for y in range(ylo,yhi)])
            cols.append([float(np.abs(gray[ytop:ybottom,x+2]-gray[ytop:ybottom,x-2]).mean()) for x in range(xlo,xhi)])
    finally:
        cap.release()
    if len(rows)<2:return estimated,False
    rs=np.median(np.asarray(rows),axis=0)
    cs=np.median(np.asarray(cols),axis=0)
    rx=xlo+int(np.argmax(cs))
    # A webcam retangular mais comum é ~16:9; preferir o seam próximo
    # dessa proporção evita confundir linhas do chão da gameplay com bordas.
    # Apenas uma preferência: se não houver borda confiável, mantém a ROI inicial.
    expected_y=ex.y+(rx-ex.x)/1.78
    yy=np.arange(ylo,yhi,dtype=np.float32)
    weighted_y=rs*np.exp(-np.abs(yy-expected_y)/max(25,ex.h*.30))
    ry=ylo+int(np.argmax(weighted_y))
    chosen_horizontal=float(rs[ry-ylo])
    strong_y=chosen_horizontal>max(15.,float(np.median(rs))*1.55)
    strong_x=cs.max()>max(13.,float(np.median(cs))*1.40)
    if not (strong_x and strong_y):return estimated,False
    # Do not choose an internal shelf/edge if it cuts through a face.
    if rx<fx+fw+10*scale or ry<fy+fh+4*scale:return estimated,False
    new_right=_even((rx+2)/scale)
    new_bottom=_even((ry+2)/scale)
    updated=Rect(estimated.x,estimated.y,
                 min(frame_w-estimated.x,new_right-estimated.x),
                 min(frame_h-estimated.y,new_bottom-estimated.y))
    try:updated.validate(frame_w,frame_h)
    except ValueError:return estimated,False
    return updated,True


def _group_faces(hits, sw,sh, sample_count):
    """Cluster detections by stable screen position across distinct samples."""
    clusters=[]
    for sample_idx,x,y,w,h in hits:
        cx=x+w/2;cy=y+h/2
        found=None;best=0.105
        for group in clusters:
            if sample_idx in group['samples']:
                continue
            gx=group['cx']; gy=group['cy']
            distance=math.hypot((cx-gx)/sw,(cy-gy)/sh)
            if distance<best:
                found=group;best=distance
        if found is None:
            clusters.append({'cx':cx,'cy':cy,'faces':[(x,y,w,h)],'samples':{sample_idx}})
        else:
            found['faces'].append((x,y,w,h));found['samples'].add(sample_idx)
            n=len(found['faces']);found['cx']+=(cx-found['cx'])/n;found['cy']+=(cy-found['cy'])/n
    candidates=[]
    for group in clusters:
        count=len(group['samples']);persistence=count/max(1,sample_count)
        if count<max(3,math.ceil(sample_count*.43)):
            continue
        cx,cy=group['cx']/sw,group['cy']/sh
        dist_to_corner=min(math.hypot(cx-x,cy-y) for x,y in ((0,0),(1,0),(0,1),(1,1)))
        corner=max(0.0,1-dist_to_corner/.70)
        # A persistent face in the central gameplay is not automatically a webcam.
        if corner<.40:
            continue
        widths=sorted(r[2] for r in group['faces']);heights=sorted(r[3] for r in group['faces'])
        w=widths[len(widths)//2];h=heights[len(heights)//2]
        if w/sw>.25 or h/sh>.40:continue  # likely full-screen face, not webcam overlay
        jitter=math.sqrt(sum(((x+r_w/2-group['cx'])/sw)**2+((y+r_h/2-group['cy'])/sh)**2
                            for x,y,r_w,r_h in group['faces'])/len(group['faces']))
        stability=max(0.0,1-jitter/.12)
        confidence=round(min(.97, .55*persistence+.25*corner+.20*stability),3)
        candidates.append({'confidence':confidence,'persistence':round(persistence,3),
                           'hits':count,'center':(group['cx'],group['cy']),
                           'face':(group['cx']-w/2,group['cy']-h/2,w,h),
                           'stability':round(stability,3)})
    return sorted(candidates,key=lambda c:c['confidence'],reverse=True)


def detect_webcam(source, *, start=0.0, seconds=32.0, manual_region=None,
                  confidence_threshold=.64, samples=10, top_ratio=.40):
    """Analyze a brief portion of a source recording using low-res frame samples.

    Returns a reviewable region and quality warnings, never promises full semantic
    webcam/game segmentation or active speaker detection.
    """
    import cv2
    from .quality import probe_source
    source=Path(source).expanduser().resolve()
    if not source.is_file():raise FileNotFoundError(source)
    metadata=probe_source(source)
    fw=int(metadata['display_width']);fh=int(metadata['display_height'])
    if not 0.30<=top_ratio<=0.60:raise ValueError('Divisão superior fora do intervalo 30–60%')
    warnings=[]
    if manual_region is not None and str(manual_region).strip():
        webcam=Rect.parse(manual_region).validate(fw,fh)
        confidence=1.0;method='manual';sampled=0;hits=0
        warnings.append('Região indicada manualmente: confira se ela contém apenas a webcam.')
    else:
        if fw<fh:
            raise WebcamReviewRequired('Este arquivo já é vertical; pode ser um corte pronto. Use a gravação horizontal original ou selecione a região da webcam manualmente.')
        cap=cv2.VideoCapture(str(source))
        if not cap.isOpened():raise ValueError('OpenCV não conseguiu abrir a gravação.')
        try:
            cascade=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
            if cascade.empty():raise RuntimeError('OpenCV sem modelo Haar de rostos.')
            duration=float(metadata['duration'])
            if duration<=0:raise ValueError('Duração inválida')
            first=min(max(0.0,float(start)),max(0,duration-.12))
            span=min(max(.15,float(seconds)),max(.12,duration-first-.03))
            n=min(16,max(3,int(samples)))
            times=[first+(span*(i+.5)/n) for i in range(n)]
            scale=min(1.0,800/max(fw,fh))
            hits=[];sampled=0
            for i,t in enumerate(times):
                cap.set(cv2.CAP_PROP_POS_MSEC,float(t)*1000)
                ok,frame=cap.read()
                if not ok:continue
                sampled+=1
                width,height=frame.shape[1],frame.shape[0]
                ratio=min(1.0,800/max(width,height))
                preview=cv2.resize(frame,(round(width*ratio),round(height*ratio)),interpolation=cv2.INTER_AREA) if ratio<1 else frame
                gray=cv2.cvtColor(preview,cv2.COLOR_BGR2GRAY)
                gray=cv2.equalizeHist(gray)
                faces=cascade.detectMultiScale(gray,scaleFactor=1.09,minNeighbors=4,minSize=(24,24))
                for x,y,w,h in faces:
                    hits.append((i,int(x/ratio),int(y/ratio),int(w/ratio),int(h/ratio)))
            if sampled<3:raise WebcamReviewRequired('Não foi possível obter quadros suficientes para detectar webcam.')
            candidates=_group_faces(hits,fw,fh,sampled)
            if not candidates:
                raise WebcamReviewRequired('Webcam não identificada com confiança. Isso pode ocorrer sem rosto visível ou com facecam fora dos cantos. Indique a região manualmente.')
            best=candidates[0]
            confidence=best['confidence']
            if confidence<float(confidence_threshold):
                raise WebcamReviewRequired(f'Detecção incerta ({confidence:.2f}); corrija a região da webcam manualmente.')
            if len(candidates)>1 and (confidence-candidates[1]['confidence']<.10):
                raise WebcamReviewRequired('Foram encontradas duas regiões faciais concorrentes; informe a webcam manualmente.')
            webcam=_make_webcam_roi(*best['face'],fw,fh)
            refined,was_refined=_refine_rectangular_overlay(source,webcam,best['face'],
                fw,fh,first,span)
            if was_refined:webcam=refined
            method='face_temporal_heuristic'+('_seam_refined' if was_refined else '')
            hits=best['hits']
            if not was_refined:
                warnings.append('Bordas da webcam estimadas a partir do rosto; confirme a região na prévia.')
            else:
                warnings.append('Bordas retangulares detectadas por descontinuidade visual; ainda é necessária revisão da prévia.')
        finally:
            cap.release()
    top_height=1920*top_ratio
    bottom_height=1920-top_height
    gameplay=gameplay_region(fw,fh,webcam,1080,round(bottom_height))
    # Coverage after a cover-scale; effective source pixels visible in each pane.
    def amplification(r,pw,ph):
        return max(pw/r.w,ph/r.h)
    cam_scale=amplification(webcam,1080,round(top_height))
    if cam_scale>2.3:
        warnings.append(f'Webcam pequena: ampliação estimada de {cam_scale:.1f}×. Exportar em 1080p não recupera detalhes inexistentes.')
    if gameplay.w/fw<.65 or gameplay.h/fh<.65:
        warnings.append('Para evitar duplicar a webcam, parte da gameplay/HUD será excluída. Verifique a prévia e corrija manualmente se necessário.')
    return {'source':str(source),'source_width':fw,'source_height':fh,
            'webcam':asdict(webcam),'gameplay':asdict(gameplay),
            'method':method,'confidence':confidence,'samples_decoded':sampled,
            'face_samples':hits,'top_ratio':float(top_ratio),
            'webcam_upscale_factor':round(cam_scale,2),
            'quality_warnings':warnings,
            'limitations':'Heurística facial, sem segmentação semântica; nenhuma recuperação de pixels cobertos pela webcam.'}


def write_detection(report,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return path
