"""Offline Japanese PNG/single-page PDF demo. Emits only allowlisted facts, never raw OCR."""
import argparse
import io
import json
import re
import shutil
import socket
import subprocess
import sys
import unicodedata
from pathlib import Path

STATUS = {'一部受付': '書類を一部受領', '受付完了': '書類を受領', '受付待ち': '書類の受領待ち'}
TIME = {'午後二時':'14:00','午後三時':'15:00','午後四時':'16:00',
        '14:00':'14:00','15:00':'15:00','16:00':'16:00'}
LANG = {'horizontal': ('jpn','6'), 'vertical': ('jpn_vert','5')}
MAX_SIZE = 12 * 1024 * 1024
MAX_PIXELS = 12_000_000

def extract_facts(text):
    # Strict one-line labels; do not use fuzzy correction, free text or generic regex replacement.
    hits = {key: [] for key in ('受付状況', '回答期限')}
    for raw in unicodedata.normalize('NFKC',text).splitlines():
        line = ''.join(raw.split())
        for key, values in [('受付状況', STATUS), ('回答期限', TIME)]:
            if line.startswith(key):
                m = re.fullmatch(re.escape(key) + r'[:︓｜]([^:｜]+|[0-9]{2}:[0-9]{2})', line)
                # The status/response vocabulary is fixed, even if OCR parsed other text.
                value = values.get(m.group(1)) if m else None
                hits[key].append(value)
    if any(len(v) != 1 or v[0] is None for v in hits.values()):
        raise ValueError('ambiguous or missing fixed field')
    return {'status': hits['受付状況'][0], 'next_business_day_time': hits['回答期限'][0]}

def render(path):
    from PIL import Image
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_SIZE:
        raise ValueError('input size')
    if path.suffix.lower()=='.png':
        with Image.open(path) as image:
            if image.format!='PNG' or getattr(image,'n_frames',1)!=1 or image.width*image.height>MAX_PIXELS:
                raise ValueError('not a bounded PNG')
            rgb=image.convert('RGBA')
            plain=Image.new('RGB',rgb.size,'white')
            plain.paste(rgb,mask=rgb.getchannel('A'))
            buf=io.BytesIO()
            plain.save(buf,format='PNG')
            return buf.getvalue()
    if path.suffix.lower()=='.pdf':
        import pymupdf
        with pymupdf.open(path) as pdf:
            if not pdf.is_pdf or pdf.is_encrypted or pdf.page_count!=1:
                raise ValueError('unsupported PDF')
            page=pdf[0]; scale=2.0
            w,h=page.rect.width,page.rect.height
            if not 0<w*h*scale*scale<=MAX_PIXELS or max(w,h)*scale>6000:
                raise ValueError('page bounds')
            # OCR only the visible rendered page; do not use the PDF text layer or metadata.
            return page.get_pixmap(matrix=pymupdf.Matrix(scale,scale), alpha=False, annots=False).tobytes('png')
    raise ValueError('unsupported extension')

def offline():
    if not sys.platform.startswith('linux'):
        return 'local_processing_os_network_isolation_unverified'
    from audio_auto import linux_no_network
    linux_no_network()
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM):
            pass
    except PermissionError:
        return 'linux_no_new_sockets'
    raise RuntimeError('network guard verification failed')

def recognize(path, layout, data):
    language, psm = LANG[layout]
    if not data.is_dir() or not (data/(language+'.traineddata')).is_file():
        raise ValueError('local OCR language data missing')
    binary=shutil.which('tesseract')
    if not binary:
        raise ValueError('local Tesseract missing')
    image=render(path)
    p=subprocess.run([binary,'stdin','stdout','--tessdata-dir',str(data),'-l',language,'--oem','1','--psm',psm],
                     input=image,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=24)
    if p.returncode or len(p.stdout)>200_000:
        raise ValueError('OCR failed')
    return extract_facts(p.stdout.decode('utf-8'))

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source',type=Path)
    cli.add_argument('--layout',choices=LANG,default='horizontal')
    cli.add_argument('--tessdata-dir',required=True,type=Path)
    args=cli.parse_args()
    try:
        guard=offline()
        facts=recognize(args.source,args.layout,args.tessdata_dir)
    except Exception:  # Never expose decoder exception text (which can contain source values or paths).
        print('BLOCKED_REVIEW_REQUIRED: local Japanese OCR not verified.',file=sys.stderr)
        return 2
    sys.stdout.buffer.write((json.dumps({'state':'REVIEW_REQUIRED','layout':args.layout,'network_guard':guard,'facts':facts},ensure_ascii=False)+'\n').encode('utf-8'))
    return 0

if __name__=='__main__':
    sys.exit(main())
