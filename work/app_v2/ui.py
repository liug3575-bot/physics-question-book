from __future__ import annotations
import copy
from dataclasses import asdict
import html
import os
from pathlib import Path
import re
import tempfile

from PIL.ImageQt import ImageQt
from PySide6.QtCore import Qt,QSize,Signal,QThread,QRectF,QPointF,QUrl
from PySide6.QtGui import QPixmap,QPainter,QColor,QPen,QIcon,QDesktopServices,QShortcut,QKeySequence
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,
    QListWidget,QListWidgetItem,QSplitter,QPlainTextEdit,QComboBox,QDoubleSpinBox,QSpinBox,QCheckBox,QLineEdit,
    QFrame,QFileDialog,QMessageBox,QDialog,QDialogButtonBox,QAbstractItemView,QTabWidget,QTextBrowser,QSizePolicy,
    QProgressBar,QInputDialog)

from model import Question,Figure,load_source,figure_image,save_project,load_project,split_question
from exporter import Settings,export_questions,blocks
from recognition import LocalRecognizer,cloud_recognize,recognize_question
from preferences import PathPreferences

STYLE='''
QMainWindow,QDialog {background:#f3f5f8;}
QWidget {font-family:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI";font-size:13px;color:#243247;}
QFrame#card {background:white;border:1px solid #e0e6ef;border-radius:10px;}
QLabel#heading {font-size:15px;font-weight:600;color:#172b49;}
QLabel#muted {font-size:12px;color:#7b8798;}
QPushButton {background:white;border:1px solid #d8e0eb;border-radius:6px;padding:6px 10px;min-height:21px;}
QPushButton:hover {background:#eef4ff;border-color:#a7bfe8;}
QPushButton:disabled {background:#f5f7fa;color:#b1bac6;border-color:#e2e7ef;}
QPushButton#primary {background:#316bdf;color:white;border-color:#316bdf;font-weight:600;}
QPushButton#primary:hover {background:#245ac5;}
QPushButton#primary:disabled {background:#b3c7ed;border-color:#b3c7ed;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {background:white;border:1px solid #d8e0eb;border-radius:5px;padding:6px;min-height:20px;}
QLineEdit:focus,QPlainTextEdit:focus {border-color:#4a80e5;}
QPlainTextEdit,QTextBrowser {background:white;border:1px solid #dde4ed;border-radius:7px;padding:8px;font-size:14px;}
QListWidget {background:white;border:none;outline:none;}
QListWidget::item {padding:5px;border-radius:6px;margin:2px;border:1px solid transparent;}
QListWidget::item:selected {background:#eaf1ff;border-color:#c2d4f6;color:#2156b2;}
QListWidget::item:hover {background:#f3f6fb;}
QTabWidget::pane {background:white;border:1px solid #e0e6ef;border-radius:8px;}
QTabBar::tab {padding:9px 16px;border:none;background:#e9edf4;color:#6a788b;}
QTabBar::tab:selected {background:white;color:#245dc9;}
QSplitter::handle {background:transparent;width:10px;}
QProgressBar {border:none;background:#e2eafa;max-height:5px;border-radius:2px;}
QProgressBar::chunk {background:#316bdf;border-radius:2px;}
'''


def label(text,muted=False):
    w=QLabel(text);w.setObjectName('muted' if muted else 'heading');return w


def button(text,slot,primary=False):
    w=QPushButton(text);w.clicked.connect(slot);w.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:w.setObjectName('primary')
    return w


def pixmap(image,limit=2000):
    image=image.copy();image.thumbnail((limit,limit));return QPixmap.fromImage(ImageQt(image))


class RegionCanvas(QWidget):
    region_drawn=Signal(tuple)
    selected=Signal(int)
    def __init__(self):
        super().__init__();self.image=None;self.figures=[];self.active=-1;self.mode='select';self.anchor=None;self.draft=None;self.recognition_crop=None
        self.setMinimumSize(220,220);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)

    def set_question(self,q):
        self.image=pixmap(load_source(q.source)) if q and q.source else None
        self.figures=q.figures if q else [];self.recognition_crop=q.recognition_crop if q else None;self.active=-1;self.draft=None;self.mode='select';self.anchor=None;self.update()

    def image_rect(self):
        if not self.image:return QRectF()
        size=self.image.size().scaled(self.size()-QSize(24,24),Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2,(self.height()-size.height())/2,size.width(),size.height())

    def point(self,p):
        r=self.image_rect()
        return QPointF(max(0.,min(1.,(p.x()-r.x())/r.width())),max(0.,min(1.,(p.y()-r.y())/r.height())))

    def mapped(self,crop):
        r=self.image_rect();l,t,b,e=crop
        return QRectF(r.x()+l*r.width(),r.y()+t*r.height(),(b-l)*r.width(),(e-t)*r.height())

    def mousePressEvent(self,event):
        if not self.image or not self.image_rect().contains(event.position()):return
        if event.button()!=Qt.MouseButton.LeftButton:return
        if self.mode!='select':
            self.anchor=self.point(event.position());self.draft=None
        else:
            for i,f in reversed(list(enumerate(self.figures))):
                if self.mapped(f.crop).contains(event.position()):self.selected.emit(i);break

    def mouseMoveEvent(self,event):
        if self.anchor is not None:
            p=self.point(event.position());a=self.anchor
            self.draft=(min(a.x(),p.x()),min(a.y(),p.y()),max(a.x(),p.x()),max(a.y(),p.y()));self.update()

    def mouseReleaseEvent(self,event):
        if self.anchor is not None:
            self.mouseMoveEvent(event);self.anchor=None
            if self.draft and self.draft[2]-self.draft[0]>.005 and self.draft[3]-self.draft[1]>.005:
                crop=self.draft;self.draft=None;self.region_drawn.emit(crop)
            self.update()

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform);p.fillRect(self.rect(),QColor('#f6f8fb'))
        if not self.image:
            p.setPen(QColor('#8a96a8'));p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'添加题目图片后在这里查看原图\n\n绿色框为导出时保留的配图');return
        rect=self.image_rect();p.drawPixmap(rect.toRect(),self.image)
        if self.recognition_crop:
            box=self.mapped(self.recognition_crop)
            shade=QColor(20,30,45,105)
            for outside in [QRectF(rect.left(),rect.top(),rect.width(),box.top()-rect.top()),QRectF(rect.left(),box.bottom(),rect.width(),rect.bottom()-box.bottom()),QRectF(rect.left(),box.top(),box.left()-rect.left(),box.height()),QRectF(box.right(),box.top(),rect.right()-box.right(),box.height())]:p.fillRect(outside,shade)
            p.setPen(QPen(QColor('#df8a29'),3,Qt.PenStyle.DashLine));p.drawRect(box)
            p.fillRect(QRectF(box.x(),box.y(),105,22),QColor('#df8a29'));p.setPen(QColor('white'));p.drawText(QRectF(box.x(),box.y(),105,22),Qt.AlignmentFlag.AlignCenter,'识别范围')
        for i,f in enumerate(self.figures):
            box=self.mapped(f.crop);color=QColor('#316bdf' if i==self.active else '#21a172')
            p.fillRect(box,QColor(color.red(),color.green(),color.blue(),20));p.setPen(QPen(color,2));p.drawRect(box)
            p.fillRect(QRectF(box.x(),box.y(),50,20),color);p.setPen(QColor('white'));p.drawText(QRectF(box.x(),box.y(),50,20),Qt.AlignmentFlag.AlignCenter,f'配图{i+1}')
        if self.draft:p.setPen(QPen(QColor('#df8a29'),2,Qt.PenStyle.DashLine));p.drawRect(self.mapped(self.draft))


class Job(QThread):
    succeeded=Signal(object)
    failed=Signal(str)
    progress=Signal(str)
    item=Signal(str,object)
    def __init__(self,task,parent):super().__init__(parent);self.task=task
    def run(self):
        try:self.succeeded.emit(self.task(self))
        except Exception as exc:self.failed.emit(str(exc)[:500])


class ApiDialog(QDialog):
    def __init__(self,config,parent):
        super().__init__(parent);self.setWindowTitle('联网增强设置');self.resize(500,310)
        layout=QVBoxLayout(self);layout.addWidget(label('兼容视觉模型的 API'))
        self.url=QLineEdit(config.get('base_url',''));self.url.setPlaceholderText('https://服务地址/v1')
        self.model=QLineEdit(config.get('model',''));self.model.setPlaceholderText('支持图片输入的模型名称')
        self.key=QLineEdit(config.get('key',''));self.key.setEchoMode(QLineEdit.EchoMode.Password);self.key.setPlaceholderText('API 密钥，仅在本次运行中使用')
        for name,field in [('服务地址',self.url),('视觉模型',self.model),('密钥',self.key)]:layout.addWidget(label(name,True));layout.addWidget(field)
        hint=label('选择“联网增强”并点击识别时，题目图片会发送到上述服务。\n密钥不会写入项目文件或导出的文档。',True);hint.setWordWrap(True);layout.addWidget(hint)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
    def config(self):return {'base_url':self.url.text().strip(),'model':self.model.text().strip(),'key':self.key.text().strip()}


class PathSettingsDialog(QDialog):
    def __init__(self,paths,parent):
        super().__init__(parent);self.setWindowTitle('默认路径设置');self.resize(620,250)
        layout=QVBoxLayout(self);layout.addWidget(label('分别设置添加图片与导出 Word 的默认文件夹'))
        self.import_dir=QLineEdit(paths.data['import_dir']);self.export_dir=QLineEdit(paths.data['export_dir'])
        for kind,title,edit in [('import','添加图片',self.import_dir),('export','导出 Word',self.export_dir)]:
            edit.setPlaceholderText('留空时跟随上次使用的目录');layout.addWidget(label(title,True));row=QHBoxLayout();row.addWidget(edit,1)
            row.addWidget(button('选择文件夹',lambda checked=False,e=edit,k=kind:self.choose_folder(e,paths.start_directory(k))));layout.addLayout(row)
        hint=label('固定目录始终优先；留空时记住最近目录。设置会保存到本机，下次启动继续使用。',True);hint.setWordWrap(True);layout.addWidget(hint)
        controls=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        controls.accepted.connect(self.accept);controls.rejected.connect(self.reject);layout.addWidget(controls)

    def choose_folder(self,edit,fallback):
        initial=edit.text().strip()
        folder=QFileDialog.getExistingDirectory(self,'选择默认文件夹',initial if initial and Path(initial).is_dir() else fallback)
        if folder:edit.setText(folder)


class MainWindow(QMainWindow):
    def __init__(self,preferences_path=None):
        super().__init__();self.setWindowTitle('物理题集 · 框选识别版 v2.3');self.resize(1340,860);self.setMinimumSize(1080,730)
        self.paths=PathPreferences(preferences_path)
        self.setStyleSheet(STYLE);self.setAcceptDrops(True);self.worker=None;self.job_kind='';self.dirty=False;self.project_path=None
        self.temp=tempfile.TemporaryDirectory(prefix='physics-editor-');self.local=LocalRecognizer();self.api_config={};self.last_output=None
        self._build();self._shortcuts=[]
        for key,slot in [('Ctrl+O',self.open_project_dialog),('Ctrl+S',self.save_project_dialog),('Ctrl+V',self.paste_image)]:
            shortcut=QShortcut(QKeySequence(key),self);shortcut.activated.connect(slot);self._shortcuts.append(shortcut)
        self.refresh()

    def _build(self):
        central=QWidget();self.setCentralWidget(central);root=QVBoxLayout(central);root.setContentsMargins(22,18,22,18);root.setSpacing(12)
        header=QHBoxLayout();header.addWidget(label('物理题集  识别编辑版'));header.addStretch()
        header.addWidget(button('打开项目',self.open_project_dialog));header.addWidget(button('保存项目',self.save_project_dialog))
        self.engine=QComboBox();self.engine.addItems(['本地识别','联网增强']);header.addWidget(self.engine);header.addWidget(button('联网设置',self.api_settings));header.addWidget(button('路径设置',self.path_settings));root.addLayout(header)
        self.workspace=QSplitter(Qt.Orientation.Horizontal);self.workspace.setChildrenCollapsible(False)
        side=QFrame();side.setObjectName('card');side.setMinimumWidth(235);sl=QVBoxLayout(side);sl.setContentsMargins(12,14,12,12)
        sl.addWidget(label('题目列表'));imports=QHBoxLayout();imports.addWidget(button('+ 添加图片',self.choose_images,True));imports.addWidget(button('空白题',self.new_question));sl.addLayout(imports)
        self.list=QListWidget();self.list.setIconSize(QSize(54,46));self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove);self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.currentRowChanged.connect(self.current_changed);self.list.model().rowsMoved.connect(self.reordered);sl.addWidget(self.list,1)
        actions=QHBoxLayout();actions.addWidget(button('上移',lambda:self.move_question(-1)));actions.addWidget(button('下移',lambda:self.move_question(1)));actions.addWidget(button('移除',self.remove_question));sl.addLayout(actions)
        sl.addWidget(button('识别未处理题目',self.recognize_all,True));sl.addWidget(button('重新识别当前题',self.recognize_current));sl.addWidget(button('在光标处拆分题目',self.split_current))
        hint=label('每张图片默认一道题。\n题文可直接编辑，配图可单独调整。\n保存项目可保留校正内容。',True);hint.setWordWrap(True);sl.addWidget(hint);self.workspace.addWidget(side)
        right=QWidget();rl=QVBoxLayout(right);rl.setContentsMargins(0,0,0,0);rl.setSpacing(10)
        self.tabs=QTabWidget();edit_page=QWidget();el=QVBoxLayout(edit_page);el.setContentsMargins(12,12,12,12)
        edit_split=QSplitter(Qt.Orientation.Horizontal);edit_split.setChildrenCollapsible(False)
        source=QWidget();s=QVBoxLayout(source);s.setContentsMargins(0,0,4,0);s.addWidget(label('原图与配图区域'))
        recognition_modes=QHBoxLayout();recognition_modes.addWidget(button('框选识别范围',lambda:self.draw_mode('recognition')));recognition_modes.addWidget(button('恢复整图',self.reset_recognition_region));recognition_modes.addWidget(button('识别当前范围',self.recognize_current,True));s.addLayout(recognition_modes)
        modes=QHBoxLayout();self.add_region=button('框选配图',lambda:self.draw_mode('add'));self.redraw=button('重框配图',lambda:self.draw_mode('replace'));self.formula_region=button('框选公式',lambda:self.draw_mode('formula'))
        for b in [self.add_region,self.redraw,self.formula_region]:modes.addWidget(b)
        s.addLayout(modes);self.canvas=RegionCanvas();self.canvas.region_drawn.connect(self.on_region);self.canvas.selected.connect(self.select_figure);s.addWidget(self.canvas,1)
        self.source_hint=label('点击绿色框选中配图；框选后可在右侧改尺寸。',True);self.source_hint.setWordWrap(True);s.addWidget(self.source_hint);edit_split.addWidget(source)
        text_panel=QWidget();t=QVBoxLayout(text_panel);t.setContentsMargins(5,0,0,0)
        text_header=QHBoxLayout();text_header.addWidget(label('可编辑题文'));text_header.addStretch();text_header.addWidget(button('插入公式',self.insert_formula));t.addLayout(text_header)
        self.editor=QPlainTextEdit();self.editor.setPlaceholderText('识别后，题干和选项显示在这里。\n你可以直接修改文字、数字和填空。\n\n公式支持 $I=\\frac{U}{R}$ 格式。');self.editor.textChanged.connect(self.text_changed);t.addWidget(self.editor,1)
        self.state_label=label('尚未选择题目',True);t.addWidget(self.state_label)
        self.figure_list=QComboBox();self.figure_list.currentIndexChanged.connect(self.figure_changed);t.addWidget(self.figure_list)
        props=QGridLayout();props.addWidget(label('配图宽度',True),0,0);props.addWidget(label('插入位置',True),0,1);props.addWidget(label('对齐',True),0,2)
        self.figure_width=QDoubleSpinBox();self.figure_width.setRange(.3,7.74);self.figure_width.setDecimals(2);self.figure_width.setSingleStep(.2);self.figure_width.setSuffix(' cm');self.figure_width.valueChanged.connect(self.figure_properties)
        self.figure_after=QSpinBox();self.figure_after.setRange(0,999);self.figure_after.setPrefix('第 ');self.figure_after.setSuffix(' 段后');self.figure_after.valueChanged.connect(self.figure_properties)
        self.figure_align=QComboBox();self.figure_align.addItems(['居中','靠左','靠右']);self.figure_align.currentIndexChanged.connect(self.figure_properties)
        props.addWidget(self.figure_width,1,0);props.addWidget(self.figure_after,1,1);props.addWidget(self.figure_align,1,2);t.addLayout(props)
        self.figure_preview=QLabel('没有独立配图');self.figure_preview.setAlignment(Qt.AlignmentFlag.AlignCenter);self.figure_preview.setFixedHeight(125);self.figure_preview.setStyleSheet('background:#f7f9fc;border:1px solid #e7ecf4;border-radius:6px;');t.addWidget(self.figure_preview)
        figure_actions=QHBoxLayout();self.figure_white=QCheckBox('背景净白');self.figure_white.setChecked(True);self.figure_white.setToolTip('去除照片纸张底色，预览和导出同步。浅色标注或灰度填充受影响时，可取消勾选恢复原图。');self.figure_white.toggled.connect(self.figure_properties);figure_actions.addWidget(self.figure_white);figure_actions.addStretch();figure_actions.addWidget(button('移除配图',self.remove_figure));figure_actions.addWidget(button('导出配图',self.save_figure));t.addLayout(figure_actions)
        edit_split.addWidget(text_panel);edit_split.setSizes([500,520]);el.addWidget(edit_split,1);self.tabs.addTab(edit_page,'识别与编辑')
        self.preview=QTextBrowser();self.preview.setOpenExternalLinks(False);self.preview.setMinimumWidth(300);self.tabs.addTab(self.preview,'题目预览');self.tabs.currentChanged.connect(self.update_preview);rl.addWidget(self.tabs,1)
        settings=QFrame();settings.setObjectName('card');grid=QGridLayout(settings);grid.setContentsMargins(14,10,14,10)
        self.title=QLineEdit('错题练习集');self.title.setMaxLength(80);self.title.textChanged.connect(self.settings_changed)
        self.columns=QComboBox();self.columns.addItems(['A4 双栏','A4 单栏']);self.columns.currentIndexChanged.connect(self.settings_changed)
        self.start=QSpinBox();self.start.setRange(1,99999);self.start.valueChanged.connect(self.settings_changed)
        self.blank=QSpinBox();self.blank.setRange(0,8);self.blank.setSuffix(' 行');self.blank.valueChanged.connect(self.settings_changed)
        self.fontsize=QDoubleSpinBox();self.fontsize.setRange(8,16);self.fontsize.setSingleStep(.5);self.fontsize.setValue(10.5);self.fontsize.setSuffix(' 磅');self.fontsize.valueChanged.connect(self.settings_changed)
        self.separator=QCheckBox('栏间分隔线');self.separator.setChecked(True);self.separator.toggled.connect(self.settings_changed)
        for col,(name,field) in enumerate([('题集标题',self.title),('页面',self.columns),('起始题号',self.start),('留白',self.blank),('字号',self.fontsize)]):grid.addWidget(label(name,True),0,col);grid.addWidget(field,1,col)
        grid.addWidget(self.separator,1,5);grid.setColumnStretch(0,2);rl.addWidget(settings);self.workspace.addWidget(right);self.workspace.setSizes([255,1040]);root.addWidget(self.workspace,1)
        self.progress=QProgressBar();self.progress.setRange(0,0);self.progress.setTextVisible(False);self.progress.hide();root.addWidget(self.progress)
        bottom=QHBoxLayout();self.status=label('添加图片，识别后即可编辑题文与独立配图。',True);self.status.setWordWrap(True);bottom.addWidget(self.status,1)
        self.stop=button('停止识别',self.stop_job);self.stop.hide();bottom.addWidget(self.stop)
        self.open_output=button('打开 Word',self.open_last);self.open_output.hide();bottom.addWidget(self.open_output)
        self.export_button=button('导出 Word',self.export_dialog,True);self.export_button.setMinimumWidth(150);bottom.addWidget(self.export_button);root.addLayout(bottom)

    def current(self):
        row=self.list.currentItem();return row.data(Qt.ItemDataRole.UserRole) if row else None

    def ordered_questions(self):return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]

    def export_settings(self):return Settings(self.title.text().strip(),2 if self.columns.currentIndex()==0 else 1,self.start.value(),self.blank.value(),self.separator.isChecked(),self.fontsize.value())

    def busy(self):return self.worker is not None

    def append_question(self,q):
        row=QListWidgetItem();row.setData(Qt.ItemDataRole.UserRole,q);row.setSizeHint(QSize(180,65))
        if q.source:
            try:row.setIcon(QIcon(pixmap(load_source(q.source),100)))
            except Exception:pass
        self.list.addItem(row);self.list.setCurrentItem(row);self.dirty=True;self.refresh()

    def add_paths(self,paths):
        if self.busy():return
        existing={os.path.normcase(os.path.abspath(q.source)) for q in self.ordered_questions() if q.source};errors=[]
        all_paths=[]
        for path in paths:
            p=Path(path)
            if p.is_dir():all_paths.extend(str(x) for x in p.iterdir() if x.suffix.lower() in {'.png','.jpg','.jpeg','.webp','.bmp','.tif','.tiff'})
            else:all_paths.append(str(p))
        for path in all_paths:
            path=os.path.abspath(path)
            if os.path.normcase(path) in existing:continue
            try:load_source(path)
            except Exception:errors.append(Path(path).name);continue
            self.append_question(Question(path));existing.add(os.path.normcase(path))
        if errors:QMessageBox.warning(self,'部分图片未添加','无法读取：\n'+'\n'.join(errors[:6]))
        self.status.setText(f'共 {self.list.count()} 道题。点击“识别未处理题目”开始。')

    def choose_images(self):
        paths,_=QFileDialog.getOpenFileNames(self,'选择题目图片',self.paths.start_directory('import'),'图片 (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)')
        if paths:
            self.add_paths(sorted(paths,key=lambda p:[(1,int(v)) if v.isdigit() else (0,v.casefold()) for v in re.split(r'(\d+)',Path(p).name)]))
            self.remember_directory('import',str(Path(paths[0]).parent))

    def remember_directory(self,kind,directory):
        try:self.paths.remember(kind,directory)
        except OSError:self.status.setText(self.status.text()+'（本次目录未能记住，可在路径设置中重试。）')

    def path_settings(self):
        dialog=PathSettingsDialog(self.paths,self)
        while dialog.exec()==QDialog.DialogCode.Accepted:
            try:self.paths.set_defaults(dialog.import_dir.text(),dialog.export_dir.text())
            except (ValueError,OSError) as exc:QMessageBox.warning(self,'路径未保存',str(exc));continue
            self.status.setText('默认路径已保存，下次添加图片、导出 Word 及重新启动后生效。');break

    def paste_image(self):
        if self.busy():return
        focused=QApplication.focusWidget()
        if isinstance(focused,(QPlainTextEdit,QLineEdit)):
            focused.paste();return
        clipboard=QApplication.clipboard();mime=clipboard.mimeData()
        if mime.hasUrls():self.add_paths([u.toLocalFile() for u in mime.urls() if u.isLocalFile()]);return
        image=clipboard.image()
        if image.isNull():return
        from uuid import uuid4
        path=Path(self.temp.name)/(uuid4().hex+'.png');image.save(str(path),'PNG');self.add_paths([str(path)])

    def new_question(self):
        self.append_question(Question('',state='手动编辑'));self.editor.setFocus()

    def split_current(self):
        q=self.current()
        if not q:return
        try:first,second=split_question(q,self.editor.textCursor().position())
        except ValueError as exc:QMessageBox.information(self,'选择拆分位置',str(exc));return
        index=self.list.currentRow();self.list.item(index).setData(Qt.ItemDataRole.UserRole,first)
        row=QListWidgetItem();row.setData(Qt.ItemDataRole.UserRole,second);row.setIcon(self.list.item(index).icon());row.setSizeHint(QSize(180,65))
        self.list.insertItem(index+1,row);self.list.setCurrentItem(row);self.dirty=True;self.refresh();self.status.setText('已拆分为两道题，原图可继续分别框选配图。')

    def refresh(self):
        for i,q in enumerate(self.ordered_questions()):self.list.item(i).setText(f'题目 {self.start.value()+i}\n{q.state}')
        self.export_button.setEnabled(bool(self.list.count()) and not self.busy())

    def current_changed(self,*_):
        q=self.current();self.editor.blockSignals(True);self.editor.setPlainText(q.text if q else '');self.editor.blockSignals(False)
        try:self.canvas.set_question(q)
        except Exception:self.canvas.set_question(None);self.status.setText('原图文件不可用，请重新添加。')
        self.state_label.setText((q.state+(f' · 模型置信度 {q.confidence:.0%}' if q.confidence is not None else '')) if q else '尚未选择题目')
        self.state_label.setToolTip('模型置信度不是实测准确率。数字、下标和复杂公式请对照原图校对。')
        self.editor.setEnabled(q is not None);self.populate_figures();self.update_preview();self.refresh()

    def reordered(self,*_):self.dirty=True;self.refresh()

    def move_question(self,offset):
        row=self.list.currentRow();target=row+offset
        if row>=0 and 0<=target<self.list.count():item=self.list.takeItem(row);self.list.insertItem(target,item);self.list.setCurrentRow(target);self.dirty=True;self.refresh()

    def remove_question(self):
        if self.list.currentRow()>=0:self.list.takeItem(self.list.currentRow());self.dirty=True;self.current_changed()

    def text_changed(self):
        q=self.current()
        if q:q.text=self.editor.toPlainText();q.state='已编辑';self.dirty=True;self.state_label.setText('已编辑 · 修改会保留到项目和导出的 Word');self.update_preview();self.refresh()

    def settings_changed(self,*_):
        if not hasattr(self,'figure_width'):return
        self.dirty=True;self.figure_width.setMaximum(self.export_settings().column_width);self.separator.setEnabled(self.columns.currentIndex()==0);self.refresh();self.update_preview()

    def populate_figures(self,index=0):
        q=self.current();self.figure_list.blockSignals(True);self.figure_list.clear()
        if q:
            for i,f in enumerate(q.figures):self.figure_list.addItem(f'配图 {i+1}   ·   {f.width_cm:g} cm')
        self.figure_list.setCurrentIndex(min(index,self.figure_list.count()-1));self.figure_list.blockSignals(False);self.figure_changed()

    def selected_figure(self):
        q=self.current();i=self.figure_list.currentIndex()
        return q.figures[i] if q and 0<=i<len(q.figures) else None

    def select_figure(self,index):self.figure_list.setCurrentIndex(index)

    def figure_changed(self,*_):
        f=self.selected_figure();self.canvas.active=self.figure_list.currentIndex();self.canvas.update()
        for widget in [self.figure_width,self.figure_after,self.figure_align,self.figure_white]:widget.setEnabled(f is not None);widget.blockSignals(True)
        if f:self.figure_width.setValue(f.width_cm);self.figure_after.setValue(min(f.after,999));self.figure_align.setCurrentIndex({'center':0,'left':1,'right':2}[f.align]);self.figure_white.setChecked(f.white_background)
        for widget in [self.figure_width,self.figure_after,self.figure_align,self.figure_white]:widget.blockSignals(False)
        self.figure_preview_update()

    def figure_properties(self,*_):
        f=self.selected_figure()
        if f:
            f.width_cm=self.figure_width.value();f.after=self.figure_after.value();f.align=['center','left','right'][self.figure_align.currentIndex()]
            f.white_background=self.figure_white.isChecked()
            index=self.figure_list.currentIndex();self.figure_list.setItemText(index,f'配图 {index+1}   ·   {f.width_cm:g} cm')
            self.dirty=True;self.figure_preview_update();self.update_preview()

    def figure_preview_update(self):
        q,f=self.current(),self.selected_figure()
        if not q or not f:self.figure_preview.setPixmap(QPixmap());self.figure_preview.setText('没有独立配图');return
        try:
            p=pixmap(figure_image(q,f),1000)
            maximum=p.size().scaled(QSize(max(30,self.figure_preview.width()-20),115),Qt.AspectRatioMode.KeepAspectRatio)
            width=max(6,round(maximum.width()*min(1.,f.width_cm/self.export_settings().column_width)))
            self.figure_preview.setPixmap(p.scaledToWidth(width,Qt.TransformationMode.SmoothTransformation))
        except Exception:self.figure_preview.setText('配图不可用，请重新框选')

    def draw_mode(self,mode):
        q=self.current()
        if not q or not q.source:return
        if mode=='replace' and self.selected_figure() is None:QMessageBox.information(self,'选择配图','请先选择需要重新框选的配图。');return
        self.canvas.mode=mode;self.canvas.setCursor(Qt.CursorShape.CrossCursor);self.source_hint.setText('在原图上拖动鼠标，框选需要'+('识别的公式。' if mode=='formula' else '保留的示意图区域。'))
        if mode=='recognition':self.source_hint.setText('拖动鼠标框住一道完整题（含题干、选项和配图），再点击“识别当前范围”。')

    def reset_recognition_region(self):
        q=self.current()
        if not q:return
        q.recognition_crop=None;self.canvas.recognition_crop=None;self.canvas.mode='select';self.canvas.draft=None;self.canvas.anchor=None;self.canvas.setCursor(Qt.CursorShape.ArrowCursor);self.canvas.update();self.dirty=True
        self.source_hint.setText('已恢复整图识别；已有题文保留，点击“识别当前范围”可重新识别。')

    def on_region(self,crop):
        mode=self.canvas.mode;self.canvas.mode='select';self.canvas.setCursor(Qt.CursorShape.ArrowCursor)
        if mode=='recognition':
            q=self.current()
            if not q:return
            q.recognition_crop=tuple(crop);self.canvas.recognition_crop=q.recognition_crop;self.canvas.update();self.dirty=True
            self.source_hint.setText('橙色框内是识别范围，框外不识别。点击“识别当前范围”；已有题文在确认重新识别后替换。');self.status.setText('识别范围已设置；请点击“识别当前范围”应用。');return
        elif mode=='formula':self.recognize_formula(crop)
        elif mode=='replace':
            q,f=self.current(),self.selected_figure()
            if f:
                updated=copy.copy(f);updated.crop=crop
                try:figure_image(q,updated)
                except Exception as exc:QMessageBox.warning(self,'配图区域无效',str(exc));return
                f.crop=crop;self.dirty=True;self.figure_preview_update();self.canvas.update();self.update_preview()
        else:self.add_figure(crop)
        self.source_hint.setText('点击绿色框选中配图；框选后可在右侧改尺寸。')

    def add_figure(self,crop):
        q=self.current()
        if not q or not q.source:return
        f=Figure(tuple(crop),after=1)
        try:figure_image(q,f)
        except Exception as exc:QMessageBox.warning(self,'配图区域无效',str(exc));return
        q.figures.append(f);self.canvas.figures=q.figures;self.canvas.update();self.dirty=True;self.populate_figures(len(q.figures)-1);self.update_preview()

    def remove_figure(self):
        q=self.current();index=self.figure_list.currentIndex()
        if q and 0<=index<len(q.figures):q.figures.pop(index);self.dirty=True;self.populate_figures();self.canvas.update();self.update_preview()

    def save_figure(self):
        q,f=self.current(),self.selected_figure()
        if not q or not f:return
        path,_=QFileDialog.getSaveFileName(self,'导出当前配图','示意图.png','PNG 图片 (*.png)')
        if path:
            try:figure_image(q,f).save(path if path.lower().endswith('.png') else path+'.png')
            except Exception as exc:QMessageBox.warning(self,'无法保存配图',str(exc))

    def insert_formula(self):
        if not self.current():return
        text,ok=QInputDialog.getMultiLineText(self,'插入可编辑公式','输入 LaTeX 公式，例如 I=\\frac{U}{R} 或 U_1+U_2=U：','I=\\frac{U}{R}')
        if ok and text.strip():self.editor.insertPlainText('$'+text.strip().strip('$')+'$')

    def update_preview(self,*_):
        if not hasattr(self,'preview'):return
        q=self.current()
        if not q:self.preview.setHtml('');return
        from base64 import b64encode
        import io
        figures=sorted(q.figures,key=lambda f:f.after);body=[];content=blocks(q.text)
        def add_image(f):
            try:
                im=figure_image(q,f);im.thumbnail((900,1200));data=io.BytesIO();im.save(data,format='PNG');body.append(f'<p align="{f.align}"><img width="{round(min(f.width_cm,self.export_settings().column_width)*37.8)}" src="data:image/png;base64,{b64encode(data.getvalue()).decode()}"></p>')
            except Exception:body.append('<p>配图不可用</p>')
        for index,(kind,value) in enumerate(content):
            while figures and figures[0].after<=index:add_image(figures.pop(0))
            if kind=='table':body.append('<table border="1" cellspacing="0" cellpadding="5">'+''.join('<tr>'+''.join('<td>'+html.escape(cell)+'</td>' for cell in row)+'</tr>' for row in value)+'</table>')
            else:body.append('<p>'+html.escape(value)+'</p>')
        for f in figures:add_image(f)
        self.preview.setHtml('<html><body style="font-family:SimSun;font-size:'+str(self.fontsize.value())+'pt;margin:24px"><b>题目'+str(self.start.value()+max(0,self.list.currentRow()))+'</b>'+''.join(body)+'</body></html>')

    def api_settings(self):
        dialog=ApiDialog(self.api_config,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:self.api_config=dialog.config()

    def recognize_all(self):
        selected=[copy.deepcopy(q) for q in self.ordered_questions() if q.source and not q.text.strip()]
        if not selected:QMessageBox.information(self,'没有待识别题目','已编辑的题文会保留。需要替换时，请选择“重新识别当前题”。');return
        self.start_recognition(selected)

    def recognize_current(self):
        q=self.current()
        if not q or not q.source:return
        if q.text.strip() and QMessageBox.question(self,'替换当前识别结果','重新识别会替换当前题文和配图，是否继续？',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.start_recognition([copy.deepcopy(q)])

    def start_recognition(self,questions):
        online=self.engine.currentIndex()==1;config=copy.deepcopy(self.api_config);local=self.local
        if online and not all(config.get(k) for k in ('base_url','key','model')):self.api_settings();return
        def task(job):
            errors=[]
            for i,q in enumerate(questions):
                if job.isInterruptionRequested():break
                job.progress.emit(f'正在识别 {i+1}/{len(questions)}：{Path(q.source).name}')
                try:
                    result=recognize_question(q,local,config if online else None,lambda s:job.progress.emit(f'{i+1}/{len(questions)} · {s}'))
                    job.item.emit(q.id,result)
                except Exception as exc:errors.append(Path(q.source).name+'：'+str(exc)[:160])
            return {'errors':errors,'message':'识别已停止。' if job.isInterruptionRequested() else '识别完成。请检查题文、公式和配图后导出。'}
        self.start_job('recognize',task)

    def apply_recognition(self,identifier,result):
        for i,q in enumerate(self.ordered_questions()):
            if q.id==identifier:
                q.text=result.text;q.figures=result.figures;q.confidence=result.confidence;q.state=result.state;self.dirty=True
                if self.list.currentRow()==i:self.current_changed()
                self.refresh();break

    def recognize_formula(self,crop):
        q=copy.deepcopy(self.current())
        if not q:return
        image=figure_image(q,Figure(crop,white_background=False));local=self.local
        self.formula_cursor=self.editor.textCursor().position()
        self.formula_question=q.id
        self.start_job('formula',lambda job:local.recognize_formula(image))

    def start_job(self,kind,task):
        if self.busy():return
        self.job_kind=kind;self.workspace.setEnabled(False);self.export_button.setEnabled(False);self.progress.show();self.stop.setVisible(kind=='recognize');self.open_output.hide()
        self.worker=Job(task,self);self.worker.progress.connect(self.status.setText);self.worker.item.connect(self.apply_recognition);self.worker.succeeded.connect(self.job_succeeded);self.worker.failed.connect(self.job_failed);self.worker.finished.connect(self.job_finished);self.worker.start()

    def stop_job(self):
        if self.worker:self.worker.requestInterruption();self.status.setText('当前题目处理完成后停止。')

    def job_succeeded(self,result):
        if self.job_kind=='export':self.last_output=str(result);self.open_output.show();self.status.setText('Word 已导出，题文和公式可编辑，配图可在 Word 中单独缩放。');self.remember_directory('export',str(Path(result).parent))
        elif self.job_kind=='formula':
            q=self.current()
            if q and q.id==self.formula_question:
                cursor=self.editor.textCursor();cursor.setPosition(min(self.formula_cursor,len(self.editor.toPlainText())));cursor.insertText('$'+str(result)+'$');self.status.setText('公式已插入编辑区，请核对后导出。')
        else:
            self.status.setText(result['message'])
            if result.get('errors'):QMessageBox.warning(self,'部分题目识别失败','已保留原有内容。\n\n'+'\n'.join(result['errors'][:5]))

    def job_failed(self,message):self.status.setText('处理未完成，原有编辑内容已保留。');QMessageBox.warning(self,'处理失败',message)

    def job_finished(self):
        worker=self.worker;self.worker=None;worker.deleteLater();self.workspace.setEnabled(True);self.progress.hide();self.stop.hide();self.refresh()

    def start_export(self,path):
        questions=copy.deepcopy(self.ordered_questions());settings=self.export_settings()
        def task(job):export_questions(questions,settings,path,lambda i,n:job.progress.emit(f'正在排版 {i}/{n} 道题…'));return str(path)
        self.start_job('export',task)

    def export_dialog(self):
        if not self.list.count() or self.busy():return
        path,_=QFileDialog.getSaveFileName(self,'导出可编辑 Word 题集',str(Path(self.paths.start_directory('export'))/'物理错题练习集.docx'),'Word 文档 (*.docx)')
        if path:self.start_export(path if path.lower().endswith('.docx') else path+'.docx')

    def open_last(self):
        if self.last_output:QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_output))

    def save_project_dialog(self):
        if self.busy():return False
        path=self.project_path
        if not path:path,_=QFileDialog.getSaveFileName(self,'保存编辑项目','物理题集.pbook','题集项目 (*.pbook)')
        if not path:return False
        if not path.lower().endswith('.pbook'):path+='.pbook'
        try:save_project(self.ordered_questions(),asdict(self.export_settings()),path)
        except Exception as exc:QMessageBox.warning(self,'项目保存失败',str(exc));return False
        self.project_path=path;self.dirty=False;self.status.setText('项目已保存，识别和编辑内容可下次继续。');return True

    def confirm_replace(self):
        if not self.dirty:return True
        result=QMessageBox.question(self,'保存当前编辑','当前修改尚未保存，是否先保存项目？',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Save)
        if result==QMessageBox.StandardButton.Cancel:return False
        if result==QMessageBox.StandardButton.Save:return self.save_project_dialog()
        return True

    def open_project_dialog(self):
        if self.busy() or not self.confirm_replace():return
        path,_=QFileDialog.getOpenFileName(self,'打开题集项目','','题集项目 (*.pbook)')
        if not path:return
        try:questions,settings=load_project(path,Path(self.temp.name)/'projects')
        except Exception as exc:QMessageBox.warning(self,'项目无法打开',str(exc));return
        self.list.clear()
        for q in questions:self.append_question(q)
        self.title.setText(settings.get('title','错题练习集'));self.columns.setCurrentIndex(0 if settings.get('columns',2)==2 else 1);self.start.setValue(settings.get('start',1));self.blank.setValue(settings.get('blank_lines',0));self.fontsize.setValue(settings.get('font_size',10.5));self.separator.setChecked(settings.get('separator',True))
        self.project_path=path;self.dirty=False;self.current_changed();self.status.setText('项目已打开。')

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and not self.busy():event.acceptProposedAction()

    def dropEvent(self,event):
        if event.mimeData().hasUrls() and not self.busy():self.add_paths([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]);event.acceptProposedAction()

    def closeEvent(self,event):
        if self.busy():QMessageBox.information(self,'正在处理','请先等待当前处理完成，或点击“停止识别”后再关闭。');event.ignore();return
        if not self.confirm_replace():event.ignore();return
        self.temp.cleanup();event.accept()
