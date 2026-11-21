"""Native editable Word text, equations, tables and individually sized figures."""
from __future__ import annotations
from dataclasses import dataclass
import io
import re

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from lxml import etree
from latex2mathml.converter import convert as latex_to_mathml
from mathml2omml import convert as mathml_to_omml

from model import Question, figure_image, atomic_write


class ExportError(ValueError):
    pass


@dataclass
class Settings:
    title: str = '错题练习集'
    columns: int = 2
    start: int = 1
    blank_lines: int = 0
    separator: bool = True
    font_size: float = 10.5

    @property
    def column_width(self):
        return 16.7667 if self.columns == 1 else 7.74835


def _font(style, size, bold=False):
    style.font.name='SimSun'
    style.font.size=Pt(size)
    style.font.bold=bold
    style.font.color.rgb=RGBColor(0,0,0)
    fonts=style.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn('w:eastAsia'),'宋体')
    for key in ('asciiTheme','eastAsiaTheme','hAnsiTheme','cstheme'):
        fonts.attrib.pop(qn('w:'+key),None)


def equation_xml(latex: str):
    mathml = latex_to_mathml(latex)
    omml = mathml_to_omml(mathml)
    if 'xmlns:m=' not in omml:
        omml = omml.replace('<m:oMath', '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"',1)
    return etree.fromstring(omml.encode('utf-8'))


def inline(paragraph, text):
    # Do not interpret document text as HTML or executable content.
    for part in re.split(r'(\$\$[\s\S]+?\$\$|\$[^$\n]+\$|\\\([\s\S]+?\\\))',text):
        if not part:
            continue
        if part.startswith('$$') and part.endswith('$$'):
            paragraph._p.append(equation_xml(part[2:-2]))
        elif part.startswith('$') and part.endswith('$'):
            paragraph._p.append(equation_xml(part[1:-1]))
        elif part.startswith('\\(') and part.endswith('\\)'):
            paragraph._p.append(equation_xml(part[2:-2]))
        else:
            # Physics instrument suffixes become editable native subscripts.
            for token in re.split(r'([LRIUVAＳS][0-9]{1,2})',part):
                if re.fullmatch(r'[LRIUVAＳS][0-9]{1,2}',token):
                    paragraph.add_run(token[0])
                    paragraph.add_run(token[1:]).font.subscript=True
                else:
                    paragraph.add_run(token)


def blocks(text):
    lines=[]
    pending=[]
    mode=None
    for line in text.replace('\r','').split('\n'):
        if mode:
            pending.append(line)
            closed=(line.count('$$')%2==1) if mode=='display' else '\\)' in line
            if closed:
                lines.append('\n'.join(pending));pending=[];mode=None
        elif line.count('$$')%2==1:
            pending=[line];mode='display'
        elif '\\(' in line and '\\)' not in line:
            pending=[line];mode='inline'
        else:
            lines.append(line)
    if pending:
        raise ExportError('公式分隔符未闭合，请检查 $$ 或 \\( \\) 的配对。')
    output=[]
    index=0
    while index<len(lines):
        line=lines[index].strip()
        if line.startswith('|') and line.endswith('|'):
            rows=[]
            while index<len(lines) and lines[index].strip().startswith('|'):
                cells=[c.strip() for c in lines[index].strip().strip('|').split('|')]
                if not all(re.fullmatch(r':?-{2,}:?',c) for c in cells):
                    rows.append(cells)
                index+=1
            if rows:
                output.append(('table',rows))
            continue
        if line:
            output.append(('text',line))
        index+=1
    return output


def export_questions(questions: list[Question], settings: Settings, destination, progress=None):
    if not questions or settings.columns not in (1,2) or not 1<=settings.start<=99999 or not 0<=settings.blank_lines<=8 or not 8<=settings.font_size<=16:
        raise ExportError('题目为空或排版设置无效。')
    if any(not q.text.strip() for q in questions):
        raise ExportError('部分题目还没有题文，请先识别或编辑，再导出。')
    try:
        doc=Document()
        section=doc.sections[0]
        section.page_width,section.page_height=Cm(21),Cm(29.7)
        section.left_margin=section.right_margin=section.top_margin=section.bottom_margin=Cm(2.11665)
        normal=doc.styles['Normal']
        _font(normal,settings.font_size)
        normal.paragraph_format.space_after=Pt(3)
        normal.paragraph_format.line_spacing=1.15
        _font(doc.styles['Title'],14)
        for node in doc.styles['Title'].element.xpath('.//w:pBdr'):
            node.getparent().remove(node)
        title=doc.add_paragraph(settings.title.strip() or '错题练习集','Title')
        title.alignment=WD_ALIGN_PARAGRAPH.LEFT
        title.paragraph_format.space_after=Pt(7)
        cols=section._sectPr.find(qn('w:cols'))
        cols.set(qn('w:num'),'1')
        if settings.columns==2:
            section=doc.add_section(WD_SECTION_START.CONTINUOUS)
        cols=section._sectPr.find(qn('w:cols'))
        cols.set(qn('w:num'),str(settings.columns))
        cols.set(qn('w:space'),'720')
        cols.set(qn('w:sep'),'1' if settings.separator and settings.columns==2 else '0')
        heading=doc.styles.add_style('Question Number',1)
        _font(heading,settings.font_size,True)
        heading.paragraph_format.keep_with_next=True
        heading.paragraph_format.space_after=Pt(2)
        heading.paragraph_format.space_before=Pt(6)
        doc.core_properties.title=settings.title
        doc.core_properties.author=''
        for index,question in enumerate(questions):
            doc.add_paragraph(f'题目{index+settings.start}','Question Number')
            content=blocks(question.text)
            figures=sorted(question.figures,key=lambda f:f.after)
            def add_figure(fig):
                image=figure_image(question,fig)
                width=min(fig.width_cm,settings.column_width)
                height=width*image.height/image.width
                if height>18:
                    width*=18/height
                p=doc.add_paragraph()
                p.alignment={'left':WD_ALIGN_PARAGRAPH.LEFT,'center':WD_ALIGN_PARAGRAPH.CENTER,'right':WD_ALIGN_PARAGRAPH.RIGHT}[fig.align]
                p.paragraph_format.space_before=Pt(2)
                p.paragraph_format.space_after=Pt(3)
                image.thumbnail((2400,5000))
                data=io.BytesIO()
                image.save(data,format='PNG')
                shape=p.add_run().add_picture(io.BytesIO(data.getvalue()),width=Cm(width))
                shape._inline.docPr.set('descr',f'题目{settings.start+index}示意图')
            position=0
            for typ,value in content:
                while figures and figures[0].after<=position:
                    add_figure(figures.pop(0))
                if typ=='text':
                    paragraph=doc.add_paragraph()
                    inline(paragraph,value)
                else:
                    count=max(map(len,value))
                    table=doc.add_table(rows=len(value),cols=count)
                    table.style='Table Grid'
                    table.autofit=False
                    for col in table.columns:
                        col.width=Cm(settings.column_width/count)
                    for row_index,row in enumerate(value):
                        for column,cell in enumerate(row):
                            inline(table.cell(row_index,column).paragraphs[0],cell)
                    for row in table.rows:
                        for cell in row.cells:
                            cell.width=Cm(settings.column_width/count)
                position+=1
            for fig in figures:
                add_figure(fig)
            if settings.blank_lines:
                blank=doc.add_paragraph('\n'*(settings.blank_lines-1))
                blank.paragraph_format.line_spacing=Pt(16)
            if progress:
                progress(index+1,len(questions))
        atomic_write(destination,lambda p:doc.save(str(p)))
    except ExportError:
        raise
    except PermissionError as exc:
        raise ExportError('文件无法保存。请关闭同名Word/WPS文档，或更换保存位置。') from exc
    except Exception as exc:
        raise ExportError(f'导出失败，请检查题文、公式与配图。{str(exc)[:160]}') from exc
