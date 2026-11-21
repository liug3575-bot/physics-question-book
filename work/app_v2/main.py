from __future__ import annotations
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

def main():
    parser=argparse.ArgumentParser(description='物理题集 识别编辑版')
    parser.add_argument('images',nargs='*');parser.add_argument('--recognize-export');parser.add_argument('--result');parser.add_argument('--project');parser.add_argument('--columns',type=int,default=2,choices=[1,2])
    parser.add_argument('--region',type=float,nargs=4,metavar=('LEFT','TOP','RIGHT','BOTTOM'),help='批处理识别范围，原图归一化坐标0到1')
    args=parser.parse_args()
    if args.recognize_export:
        from recognition import LocalRecognizer,recognize_question
        from exporter import export_questions,Settings
        from model import save_project,Question
        try:
            engine=LocalRecognizer();questions=[recognize_question(Question(str(Path(p).resolve()),recognition_crop=tuple(args.region) if args.region else None),engine) for p in args.images]
            settings=Settings(columns=args.columns);export_questions(questions,settings,args.recognize_export)
            if args.project:save_project(questions,asdict(settings),args.project)
            report={'ok':True,'questions':len(questions),'figures':sum(len(q.figures) for q in questions),'text':[q.text for q in questions]};code=0
        except Exception as exc:report={'ok':False,'error':str(exc)};code=1
        if args.result:Path(args.result).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        if sys.stdout:print(json.dumps(report,ensure_ascii=True))
        return code
    from PySide6.QtCore import QCoreApplication,QEvent
    from PySide6.QtGui import QFont,QIcon
    from PySide6.QtWidgets import QApplication
    from ui import MainWindow
    app=QApplication(sys.argv[:1]);app.setApplicationName('物理题集识别编辑版');app.setStyle('Fusion');app.setFont(QFont('Microsoft YaHei UI',10))
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent/'assets/icon.ico')))
    window=MainWindow();window.show()
    if args.images:window.add_paths(args.images)
    code=app.exec();window.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents();return code

if __name__=='__main__':raise SystemExit(main())
