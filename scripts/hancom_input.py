"""Bounded local HWPX and HWP 5.x document input for the fixed-form preview."""
import json
import re
import stat
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

HS='{http://www.hancom.co.kr/hwpml/2011/section}'
HP='{http://www.hancom.co.kr/hwpml/2011/paragraph}'
OPF='{http://www.idpf.org/2007/opf/}'
MIME=b'application/hwp+zip'
OLE_MAGIC=b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
SECTION=re.compile(r'Contents/section[0-9]+\.xml')
# Password, distribution, DRM, certificate encryption/certificate DRM.
PROTECTED=0x2|0x4|0x10|0x100|0x400

def hwpx_sections(path):
    from document_preview import xml_part
    with zipfile.ZipFile(path) as z:
        info=z.infolist()
        if not info or len(info)>128 or len({i.filename for i in info})!=len(info) or sum(i.file_size for i in info)>20_000_000:
            raise ValueError('archive outside limits')
        if any(i.flag_bits&1 or stat.S_ISLNK(i.external_attr>>16) or '\\' in i.filename
               or i.filename.startswith('/') or '..' in i.filename.split('/') for i in info):
            raise ValueError('protected or ambiguous archive')
        if z.getinfo('mimetype').file_size!=len(MIME) or z.read('mimetype')!=MIME:raise ValueError('bad mimetype')
        # Encryption manifests are not an invitation to open/decrypt protected data.
        for name in ('META-INF/manifest.xml','META-INF/encryption.xml'):
            if name in z.namelist():
                if name.endswith('encryption.xml') or any('encrypt' in el.tag.rsplit('}',1)[-1].lower()
                    for el in xml_part(z,name).iter()):raise ValueError('protected archive')
        package=xml_part(z,'Contents/content.hpf')
        m=package.find(OPF+'manifest'); s=package.find(OPF+'spine')
        if package.tag!=OPF+'package' or m is None or s is None:raise ValueError('missing package layout')
        declared={}
        for el in m.findall(OPF+'item'):
            i,p=el.get('id'),el.get('href','')
            if not i or i in declared:raise ValueError('ambiguous manifest')
            # Accept common root-relative package hrefs and simple section names relative to content.hpf.
            if re.fullmatch(r'section[0-9]+\.xml',p):p='Contents/'+p
            declared[i]=p
        sections=[]
        for el in s.findall(OPF+'itemref'):
            if el.get('idref') not in declared:raise ValueError('unknown spine item')
            p=declared[el.get('idref')]
            if SECTION.fullmatch(p):
                if el.get('linear','yes')!='yes':raise ValueError('ambiguous reading order')
                sections.append(p)
        if not 1<=len(sections)<=12 or len(set(sections))!=len(sections) or set(sections)!={x.filename for x in info if SECTION.fullmatch(x.filename)}:
            raise ValueError('ambiguous or out-of-bounds sections')
        for p in sections:
            sec=xml_part(z,p)
            if sec.tag!=HS+'sec':raise ValueError('unsupported section namespace')
            yield sec

def hwpx_lines(path):
    for sec in hwpx_sections(path):
        for para in sec.findall(HP+'p'):
            nodes=[e for run in para.findall(HP+'run') for e in run.findall(HP+'t')]
            if any(len(e)>0 or any(c in (e.text or '') for c in '\r\n') for e in nodes):
                continue
            yield ''.join(e.text or '' for e in nodes)

def hwp_facts(path):
    if not sys.platform.startswith('linux'):
        raise ValueError('HWP binary sandbox requires Linux')
    q=subprocess.run([sys.executable,str(Path(__file__).resolve()),str(path)],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=12,check=True)
    if q.stderr or len(q.stdout)>1024:raise ValueError('unexpected worker output')
    facts=json.loads(q.stdout)
    from document_preview import STATUS,TIMES
    if set(facts)!={'status','next_business_day_time'} or facts['status'] not in STATUS.values() or facts['next_business_day_time'] not in TIMES.values():
        raise ValueError('invalid worker result')
    return facts

def binary_worker(path):
    import resource
    from document_preview import MAX_FILE, line_fields, result
    from ocr_ja import offline
    if offline()!='linux_no_new_sockets':raise ValueError('HWP isolation required')
    resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU,(7,8))
    import olefile
    import syhwp
    if (syhwp.__version__!='0.0.8' or olefile.__version__!='0.47' or not path.is_file()
        or not 0<path.stat().st_size<=MAX_FILE):raise ValueError('unverified HWP runtime or input')
    with path.open('rb') as f:
        if f.read(8)!=OLE_MAGIC:raise ValueError('expected legacy HWP 5.x')
    with olefile.OleFileIO(str(path)) as ole:
        with ole.openstream('FileHeader') as fh: header=fh.read(40)
        if len(header)!=40 or not header.startswith(b'HWP Document File') or header[35]!=5:
            raise ValueError('not HWP 5.x')
        if struct.unpack_from('<I',header,36)[0]&PROTECTED or ole.exists('ViewText'):
            raise ValueError('protected or distribution HWP')
        body=[s for s in ole.listdir() if len(s)==2 and s[0]=='BodyText' and re.fullmatch(r'Section[0-9]+',s[1])]
        if not 1<=len(body)<=12 or any(ole.get_size(s)>2_000_000 for s in body):
            raise ValueError('HWP body outside bounds')
    doc=syhwp.open(str(path))
    # Read paragraph blocks only. No preview stream, equations, images, or table values.
    texts=[b.text for b in doc.blocks if isinstance(b,syhwp.Paragraph)]
    if sum(map(len,texts))>1_000_000:raise ValueError('HWP text too large')
    return result(line_fields('\n'.join(texts)))

if __name__=='__main__':
    try:
        if len(sys.argv)!=2:raise ValueError('worker arguments')
        print(json.dumps(binary_worker(Path(sys.argv[1]))))
    except Exception:
        sys.exit(2)
