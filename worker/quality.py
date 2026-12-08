from fractions import Fraction
import json
import subprocess
from pathlib import Path

def probe_source(path):
    formats = {'.mp4':'mov','.png':'image2','.jpg':'image2','.webp':'image2'}
    p = subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-f',formats[Path(path).suffix],
                        '-show_streams','-show_format',
                        '-of','json',str(path)],timeout=30,capture_output=True,text=True,
                        encoding='utf-8',errors='replace')
    if p.returncode:
        raise RuntimeError('FFprobe não abriu a fonte: '+p.stderr[-1300:])
    info = json.loads(p.stdout)
    streams = info.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video' and not s.get('disposition',{}).get('attached_pic')), None)
    if not video: raise ValueError('Fonte sem faixa de vídeo')
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    def frac(value):
        try:
            f=Fraction(str(value))
            return f if 0 < f <= 240 else None
        except (ValueError, ZeroDivisionError): return None
    rate = frac(video.get('avg_frame_rate')) or frac(video.get('r_frame_rate')) or Fraction(30,1)
    rotation=0
    try: rotation=int(video.get('tags',{}).get('rotate',0))
    except (ValueError,TypeError): pass
    for sd in video.get('side_data_list',[]):
        if 'rotation' in sd:
            try: rotation=int(sd['rotation'])
            except (ValueError,TypeError): pass
    w, h=int(video['width']),int(video['height'])
    display_w, display_h=(h,w) if rotation%180 else (w,h)
    return {'path':str(Path(path).resolve()),'width':w,'height':h,
            'display_width':display_w,'display_height':display_h,
            'rotation':rotation,'sample_aspect_ratio':video.get('sample_aspect_ratio'),
            'fps':float(rate),'fps_ratio':str(rate.numerator)+'/'+str(rate.denominator),
            'video_codec':video.get('codec_name'), 'pixel_format':video.get('pix_fmt'),
            'color_space':video.get('color_space'), 'color_transfer':video.get('color_transfer'),
            'color_primaries':video.get('color_primaries'),
            'audio_present':audio is not None,
            'audio_channels':audio.get('channels') if audio else None,
            'duration':float(info.get('format',{}).get('duration',0) or 0)}


