"""Editable questions, independently sized figures and portable project files."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
import copy
from pathlib import Path, PurePosixPath
import hashlib
import io
import json
import os
import tempfile
import uuid
import zipfile

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 60_000_000


@dataclass
class Figure:
    crop: tuple[float,float,float,float]
    width_cm: float = 3.5
    after: int = 1
    align: str = 'center'
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    white_background: bool = True

    def validate(self):
        if len(self.crop) != 4 or not (0 <= self.crop[0] < self.crop[2] <= 1 and 0 <= self.crop[1] < self.crop[3] <= 1):
            raise ValueError('配图区域无效，请重新框选。')
        if not .3 <= self.width_cm <= 16.8 or not 0 <= self.after <= 99999:
            raise ValueError('配图尺寸或插入位置无效。')
        if self.align not in ('left','center','right'):
            raise ValueError('配图对齐方式无效。')
        if not isinstance(self.white_background, bool):
            raise ValueError('配图背景设置无效。')


@dataclass
class Question:
    source: str
    text: str = ''
    figures: list[Figure] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: str = '未识别'
    confidence: float | None = None
    recognition_crop: tuple[float,float,float,float] | None = None


def split_question(question: Question, offset: int):
    if not 0<offset<len(question.text):
        raise ValueError('请将光标放在下一道题的开头，再点击拆分。')
    before,after=question.text[:offset].rstrip(),question.text[offset:].lstrip()
    if not before or not after:
        raise ValueError('拆分位置两侧都需要有题文。')
    first,second=copy.deepcopy(question),copy.deepcopy(question)
    first.text,second.text=before,after
    second.id=uuid.uuid4().hex
    from exporter import blocks
    preceding=len(blocks(before))
    first.figures=[];second.figures=[]
    for figure in question.figures:
        value=copy.deepcopy(figure)
        if value.after>preceding:
            value.after-=preceding;second.figures.append(value)
        else:first.figures.append(value)
    first.state=second.state='已拆分，请校对'
    return first,second


def load_source(path: str) -> Image.Image:
    with Image.open(path) as image:
        if image.width * image.height > 60_000_000:
            raise ValueError('图片超过6000万像素，请先缩小。')
        rgba = ImageOps.exif_transpose(image).convert('RGBA')
        out = Image.new('RGB', rgba.size, 'white')
        out.paste(rgba, mask=rgba.getchannel('A'))
        return out


def figure_image(question: Question, figure: Figure) -> Image.Image:
    figure.validate()
    image = load_source(question.source)
    l,t,r,b = figure.crop
    box = (round(l*image.width),round(t*image.height),round(r*image.width),round(b*image.height))
    if box[0] >= box[2] or box[1] >= box[3]:
        raise ValueError('配图区域太小，请重新框选。')
    cropped = image.crop(box)
    if figure.white_background:
        from figure_processing import whiten_paper
        return whiten_paper(cropped)
    return cropped


def atomic_write(destination, writer):
    path = Path(destination)
    fd, temp = tempfile.mkstemp(prefix='.pbook-', suffix='.tmp', dir=path.parent)
    os.close(fd)
    try:
        writer(Path(temp))
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def save_project(questions: list[Question], settings: dict, destination):
    def write(path):
        with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
            records, seen = [], set()
            for question in questions:
                if question.recognition_crop is not None:Figure(question.recognition_crop).validate()
                data = asdict(question)
                if question.source:
                    payload = io.BytesIO()
                    load_source(question.source).save(payload,format='PNG')
                    raw = payload.getvalue()
                    name = 'images/' + hashlib.sha256(raw).hexdigest() + '.png'
                    if name not in seen:
                        z.writestr(name,raw)
                        seen.add(name)
                    data['source'] = name
                for fig in question.figures:
                    fig.validate()
                records.append(data)
            z.writestr('project.json', json.dumps({'version':2,'questions':records,'settings':settings},ensure_ascii=False))
    atomic_write(destination,write)


def load_project(path, cache):
    root = Path(cache).resolve()
    root.mkdir(parents=True, exist_ok=True)
    questions = []
    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > 2_000_000_000 or z.getinfo('project.json').file_size > 5_000_000:
                raise ValueError('项目文件过大。')
            data = json.loads(z.read('project.json'))
            if data.get('version') != 2 or not isinstance(data.get('questions'),list) or len(data['questions']) > 1000:
                raise ValueError('项目格式不受支持。')
            for record in data['questions']:
                record = dict(record)
                source = record.get('source','')
                if source:
                    relative = PurePosixPath(source)
                    if relative.is_absolute() or '..' in relative.parts or len(relative.parts) != 2 or relative.parts[0] != 'images' or '\\' in source or ':' in source:
                        raise ValueError('项目中的图片路径无效。')
                    dest = root / uuid.uuid4().hex / relative.name
                    dest.parent.mkdir(parents=True)
                    dest.write_bytes(z.read(source))
                    load_source(str(dest))
                    record['source'] = str(dest)
                figures = []
                for value in record.get('figures',[]):
                    value['crop'] = tuple(value['crop'])
                    fig = Figure(**value)
                    fig.validate()
                    figures.append(fig)
                record['figures'] = figures
                if record.get('recognition_crop') is not None:
                    record['recognition_crop']=tuple(record['recognition_crop'])
                    Figure(record['recognition_crop']).validate()
                if not isinstance(record.get('text',''), str):
                    raise ValueError('题目内容无效。')
                questions.append(Question(**record))
        return questions, data.get('settings',{})
    except (KeyError, TypeError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
        raise ValueError('项目损坏或格式不正确。') from exc
