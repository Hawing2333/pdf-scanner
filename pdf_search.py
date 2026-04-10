#!/usr/bin/env python3
"""
PDF 图片文字搜索工具
- 识别PDF图片中的文字（OCR）
- 搜索关键词并定位到对应页码
- 点击搜索结果可跳转PDF对应页面
- 双OCR引擎：RapidOCR（离线）+ EasyOCR（高精度，需首次联网）
"""

import fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageTk
import io
import os
import sys
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import queue
import re


# ============================================================
# 配色方案
# ============================================================

COLOR = {
    'bg':           '#F5F6FA',   # 主背景
    'header':       '#2B3A5E',   # 顶部标题栏
    'header_fg':    '#FFFFFF',
    'accent':       '#4A78E0',   # 主按钮色
    'accent_hover': '#3A65C5',
    'search':       '#28A745',   # 搜索按钮
    'search_hover': '#1E8E3A',
    'card':         '#FFFFFF',
    'card_border':  '#DEE2E6',
    'text':         '#2D3436',
    'text_sub':     '#636E72',
    'progress':     '#4A78E0',
    'success':      '#28A745',
    'warning':      '#E67E22',
    'danger':       '#E74C3C',
    'canvas_bg':    '#E8ECF1',
    'select_bg':    '#D6E4FF',
}


# ============================================================
# PDF 图片提取模块
# ============================================================

class PDFExtractor:

    def __init__(self, pdf_path, dpi=200):
        self.pdf_path = pdf_path
        self.dpi = dpi
        self.doc = None

    def open(self):
        self.doc = fitz.open(self.pdf_path)
        return self.doc

    def close(self):
        if self.doc:
            self.doc.close()
            self.doc = None

    def get_page_count(self):
        if self.doc:
            return len(self.doc)
        return 0

    def extract_page_image(self, page_num):
        if not self.doc:
            self.open()
        page = self.doc[page_num]
        zoom = self.dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return np.array(img)


# ============================================================
# PDF 预览面板
# ============================================================

class PDFPreviewPanel:

    def __init__(self, parent):
        self.doc = None
        self.total_pages = 0
        self.current_page = 0
        self.photo_images = []
        self.page_dpi = 150
        self._page_frames = None
        self._rendered = set()

        outer = ttk.Frame(parent)
        outer.pack(fill=tk.BOTH, expand=True)
        self.outer = outer

        # 顶部工具栏
        top = ttk.Frame(outer)
        top.pack(fill=tk.X, pady=(0, 4))

        self.page_info_var = tk.StringVar(value="未加载PDF")
        ttk.Label(top, textvariable=self.page_info_var,
                  font=("Microsoft YaHei", 9)).pack(side=tk.LEFT)

        nav_frame = ttk.Frame(top)
        nav_frame.pack(side=tk.RIGHT)
        ttk.Button(nav_frame, text="< 上一页", command=self.prev_page, width=8).pack(side=tk.LEFT, padx=1)
        ttk.Button(nav_frame, text="下一页 >", command=self.next_page, width=8).pack(side=tk.LEFT, padx=1)
        ttk.Label(nav_frame, text=" 跳转:").pack(side=tk.LEFT, padx=(8, 0))
        self.goto_var = tk.StringVar()
        goto_entry = ttk.Entry(nav_frame, textvariable=self.goto_var, width=5, justify='center')
        goto_entry.pack(side=tk.LEFT, padx=1)
        goto_entry.bind('<Return>', lambda e: self._do_goto())
        ttk.Button(nav_frame, text="Go", command=self._do_goto, width=3).pack(side=tk.LEFT, padx=1)

        # Canvas
        self.canvas = tk.Canvas(outer, bg=COLOR['canvas_bg'], highlightthickness=0)
        self.v_scrollbar = ttk.Scrollbar(outer, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.v_scrollbar.set)

        self.v_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.inner_frame = ttk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.inner_frame, anchor=tk.NW)

        self.inner_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.canvas_window, width=e.width))
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

    def load_pdf(self, pdf_path):
        if self.doc:
            self.doc.close()
        self.doc = fitz.open(pdf_path)
        self.total_pages = len(self.doc)
        self.current_page = 0
        self._rendered.clear()
        self.photo_images.clear()
        for w in self.inner_frame.winfo_children():
            w.destroy()
        self._page_frames = []
        for i in range(self.total_pages):
            f = ttk.Frame(self.inner_frame)
            f.pack(fill=tk.X)
            self._page_frames.append(f)
        self.page_info_var.set(f"共 {self.total_pages} 页")

    def goto_page(self, page_num):
        if not self.doc or self.total_pages == 0:
            return
        page_num = max(0, min(page_num, self.total_pages - 1))
        self.current_page = page_num
        if page_num not in self._rendered:
            self._render_page(page_num)
        self._scroll_to_page(page_num)
        self.page_info_var.set(f"第 {page_num + 1} / {self.total_pages} 页")

    def _scroll_to_page(self, page_num):
        if self._page_frames is None or page_num >= len(self._page_frames):
            return
        target = self._page_frames[page_num]
        self.canvas.update_idletasks()
        bbox = self.canvas.bbox(self.canvas_window)
        if bbox:
            y_offset = target.winfo_y()
            total_h = bbox[3] - bbox[1]
            if total_h > 0:
                fraction = y_offset / total_h
                self.canvas.yview_moveto(max(0, fraction - 0.02))

    def _render_page(self, page_num):
        if page_num in self._rendered:
            return
        page = self.doc[page_num]
        zoom = self.page_dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        photo = ImageTk.PhotoImage(img)
        self.photo_images.append(photo)

        frame = self._page_frames[page_num]
        lbl = tk.Label(frame, image=photo, bg="white", relief=tk.FLAT, borderwidth=1, padx=2, pady=2)
        lbl.pack(pady=(6, 0))
        pg = tk.Label(frame, text=f"第 {page_num + 1} 页", fg="#999", font=("Microsoft YaHei", 8))
        pg.pack(pady=(1, 6))

        self._rendered.add(page_num)
        self.inner_frame.update_idletasks()

    def prev_page(self):
        if self.current_page > 0:
            self.goto_page(self.current_page - 1)

    def next_page(self):
        if self.current_page < self.total_pages - 1:
            self.goto_page(self.current_page + 1)

    def _do_goto(self):
        try:
            n = int(self.goto_var.get())
            if 1 <= n <= self.total_pages:
                self.goto_page(n - 1)
            else:
                self.page_info_var.set(f"页码超出范围 (1~{self.total_pages})")
        except ValueError:
            pass

    def close(self):
        if self.doc:
            self.doc.close()
            self.doc = None


# ============================================================
# OCR 识别模块
# ============================================================

class RapidOCREngine:
    name = "RapidOCR"
    description = "离线引擎，无需联网"
    need_network = False

    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.engine = RapidOCR()

    def recognize(self, image):
        result, elapse = self.engine(image)
        if not result:
            return ""
        return "\n".join(line[1] for line in result)


class EasyOCREngine:
    name = "EasyOCR"
    description = "高精度引擎，首次需联网下载模型（约170MB）"
    need_network = True

    def __init__(self):
        import easyocr
        self.engine = easyocr.Reader(['ch_sim', 'en'], gpu=False, verbose=False)

    def recognize(self, image):
        result = self.engine.readtext(image, detail=0)
        return "\n".join(result)


OCR_ENGINES = {
    'rapidocr': RapidOCREngine,
    'easyocr': EasyOCREngine,
}


# ============================================================
# 搜索与索引模块
# ============================================================

class SearchIndex:

    def __init__(self):
        self.page_data = {}
        self.pdf_path = None

    def build_index(self, pdf_path, ocr_processor, dpi=200, progress_callback=None):
        self.pdf_path = pdf_path
        self.page_data = {}
        extractor = PDFExtractor(pdf_path, dpi)
        try:
            extractor.open()
            total_pages = extractor.get_page_count()
            for page_num in range(total_pages):
                if progress_callback:
                    progress_callback(page_num, total_pages, f"正在识别第 {page_num + 1}/{total_pages} 页...")
                img = extractor.extract_page_image(page_num)
                text = ocr_processor.recognize(img)
                self.page_data[page_num] = {'text': text, 'page_num': page_num}
            if progress_callback:
                progress_callback(total_pages, total_pages, "识别完成")
        finally:
            extractor.close()

    def search(self, keyword, case_sensitive=False, use_regex=False):
        results = []
        for page_num, data in sorted(self.page_data.items()):
            text = data['text']
            if use_regex:
                try:
                    flags = 0 if case_sensitive else re.IGNORECASE
                    for m in re.finditer(keyword, text, flags):
                        start, end = m.start(), m.end()
                        results.append({
                            'page': page_num + 1,
                            'matched_text': m.group(),
                            'context': self._get_context(text, start, end)
                        })
                except re.error:
                    pass
            else:
                search_text = text if case_sensitive else text.lower()
                search_keyword = keyword if case_sensitive else keyword.lower()
                start = 0
                while True:
                    pos = search_text.find(search_keyword, start)
                    if pos == -1:
                        break
                    matched = text[pos:pos + len(keyword)]
                    results.append({
                        'page': page_num + 1,
                        'matched_text': matched,
                        'context': self._get_context(text, pos, pos + len(keyword))
                    })
                    start = pos + len(keyword)
        return results

    def _get_context(self, text, start, end, window=40):
        ctx_start = max(0, start - window)
        ctx_end = min(len(text), end + window)
        prefix = text[ctx_start:start].replace('\n', ' ').strip()
        suffix = text[end:ctx_end].replace('\n', ' ').strip()
        matched = text[start:end].replace('\n', ' ').strip()
        return f"...{prefix}[{matched}]{suffix}..."


# ============================================================
# GUI 界面模块
# ============================================================

class PDFSearchApp:

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("PDF 图片文字搜索工具")
        self.root.geometry("1400x820")
        self.root.minsize(1000, 600)
        self.root.configure(bg=COLOR['bg'])

        self.search_index = SearchIndex()
        self.ocr_processors = {}
        self.is_processing = False
        self.msg_queue = queue.Queue()
        self.preview = None
        self.pdf_path = None

        self._setup_style()
        self._setup_ui()
        self._preload_rapidocr()

    def _setup_style(self):
        s = ttk.Style()
        s.theme_use('clam')

        s.configure('TFrame', background=COLOR['bg'])
        s.configure('TLabel', background=COLOR['bg'], foreground=COLOR['text'],
                     font=("Microsoft YaHei", 9))
        s.configure('TLabelframe', background=COLOR['bg'])
        s.configure('TLabelframe.Label', background=COLOR['bg'], foreground=COLOR['text_sub'],
                     font=("Microsoft YaHei", 9, "bold"))

        # 按钮
        s.configure('Accent.TButton', font=("Microsoft YaHei", 9, "bold"),
                     foreground='white', background=COLOR['accent'],
                     padding=(12, 6), borderwidth=0)
        s.map('Accent.TButton',
               background=[('active', COLOR['accent_hover'])])

        s.configure('Search.TButton', font=("Microsoft YaHei", 10, "bold"),
                     foreground='white', background=COLOR['search'],
                     padding=(16, 6), borderwidth=0)
        s.map('Search.TButton',
               background=[('active', COLOR['search_hover'])])

        s.configure('Nav.TButton', font=("Microsoft YaHei", 8),
                     padding=(6, 3))

        # 进度条
        s.configure("Custom.Horizontal.TProgressbar",
                     troughcolor=COLOR['card_border'],
                     background=COLOR['accent'],
                     thickness=18)

        # Entry
        s.configure('TEntry', padding=5)

        # Treeview
        s.configure("Result.Treeview",
                     font=("Microsoft YaHei", 9),
                     rowheight=28,
                     background=COLOR['card'],
                     fieldbackground=COLOR['card'],
                     foreground=COLOR['text'])
        s.configure("Result.Treeview.Heading",
                     font=("Microsoft YaHei", 9, "bold"),
                     background="#E8ECF1",
                     foreground=COLOR['text'],
                     relief=tk.FLAT)
        s.map("Result.Treeview",
               background=[('selected', COLOR['select_bg'])],
               foreground=[('selected', COLOR['text'])])

    def _setup_ui(self):
        # ---- 顶部标题栏 ----
        header = tk.Frame(self.root, bg=COLOR['header'], height=48)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="PDF 图片文字搜索工具", bg=COLOR['header'],
                 fg=COLOR['header_fg'], font=("Microsoft YaHei", 14, "bold")).pack(side=tk.LEFT, padx=16, pady=8)

        # 主内容
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        # ---- 第一行：文件 + 引擎 + 设置 ----
        row1 = ttk.Frame(main)
        row1.pack(fill=tk.X, pady=(0, 8))

        # 文件选择
        file_box = ttk.LabelFrame(row1, text="  PDF 文件 ", padding=6)
        file_box.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.file_var = tk.StringVar()
        entry = ttk.Entry(file_box, textvariable=self.file_var)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        ttk.Button(file_box, text="选择PDF", command=self._select_file,
                   style='Nav.TButton').pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(file_box, text="开始识别", command=self._start_ocr,
                   style='Accent.TButton').pack(side=tk.LEFT)

        # OCR 引擎
        eng_box = ttk.LabelFrame(row1, text="  OCR 引擎 ", padding=6)
        eng_box.pack(side=tk.LEFT, padx=(10, 0))
        self.engine_var = tk.StringVar(value="rapidocr")

        rf = ttk.Frame(eng_box)
        rf.pack(fill=tk.X)
        ttk.Radiobutton(rf, text="RapidOCR", variable=self.engine_var,
                         value="rapidocr", command=self._on_engine_change).pack(side=tk.LEFT)
        tk.Label(rf, text=" 无需联网", fg=COLOR['success'],
                 font=("Microsoft YaHei", 8, "bold"), bg=COLOR['bg']).pack(side=tk.LEFT)
        self.rapidocr_status = tk.Label(rf, text=" (加载中...)", fg=COLOR['warning'],
                                         font=("Microsoft YaHei", 8), bg=COLOR['bg'])
        self.rapidocr_status.pack(side=tk.LEFT)

        pf = ttk.Frame(eng_box)
        pf.pack(fill=tk.X, pady=(2, 0))
        ttk.Radiobutton(pf, text="EasyOCR ", variable=self.engine_var,
                         value="easyocr", command=self._on_engine_change).pack(side=tk.LEFT)
        tk.Label(pf, text=" 首次需联网", fg=COLOR['warning'],
                 font=("Microsoft YaHei", 8, "bold"), bg=COLOR['bg']).pack(side=tk.LEFT)
        self.easyocr_status = tk.Label(pf, text=" (未初始化)", fg=COLOR['text_sub'],
                                         font=("Microsoft YaHei", 8), bg=COLOR['bg'])
        self.easyocr_status.pack(side=tk.LEFT)

        # 设置
        set_box = ttk.LabelFrame(row1, text="  设置 ", padding=6)
        set_box.pack(side=tk.LEFT, padx=(10, 0))
        ttk.Label(set_box, text="DPI").pack(side=tk.LEFT)
        self.dpi_var = tk.StringVar(value="200")
        ttk.Combobox(set_box, textvariable=self.dpi_var,
                     values=["150", "200", "300"], width=5).pack(side=tk.LEFT, padx=4)

        # ---- 第二行：搜索 ----
        search_box = ttk.LabelFrame(main, text="  搜索 ", padding=6)
        search_box.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(search_box, text="关键词", font=("Microsoft YaHei", 9, "bold")).pack(side=tk.LEFT)
        self.keyword_var = tk.StringVar()
        self.keyword_entry = ttk.Entry(search_box, textvariable=self.keyword_var, width=40)
        self.keyword_entry.pack(side=tk.LEFT, padx=(6, 8))
        self.keyword_entry.bind('<Return>', lambda e: self._do_search())
        ttk.Button(search_box, text="搜 索", command=self._do_search,
                   style='Search.TButton').pack(side=tk.LEFT, padx=(0, 10))

        self.case_var = tk.BooleanVar()
        ttk.Checkbutton(search_box, text="区分大小写", variable=self.case_var).pack(side=tk.LEFT, padx=4)
        self.regex_var = tk.BooleanVar()
        ttk.Checkbutton(search_box, text="正则表达式", variable=self.regex_var).pack(side=tk.LEFT, padx=4)

        # ---- 进度 ----
        prog_frame = ttk.Frame(main)
        prog_frame.pack(fill=tk.X, pady=(0, 8))
        self.progress_var = tk.StringVar(value="  请先选择PDF文件并点击「开始识别」")
        self.progress_label = tk.Label(prog_frame, textvariable=self.progress_var,
                                        fg=COLOR['text_sub'], anchor=tk.W,
                                        font=("Microsoft YaHei", 9), bg=COLOR['bg'])
        self.progress_label.pack(fill=tk.X)

        self.progress_bar = ttk.Progressbar(prog_frame, mode='determinate', maximum=100,
                                             style="Custom.Horizontal.TProgressbar")
        self.progress_bar.pack(fill=tk.X, pady=(3, 0))

        # ---- 主内容区：左搜索结果 + 右PDF预览 ----
        paned = ttk.PanedWindow(main, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)

        # 左侧
        left = ttk.LabelFrame(paned, text="  搜索结果 ", padding=4)

        columns = ('page', 'context')
        self.result_tree = ttk.Treeview(left, columns=columns, show='headings',
                                         selectmode='browse', style="Result.Treeview")
        self.result_tree.heading('page', text='页码')
        self.result_tree.heading('context', text='上下文')
        self.result_tree.column('page', width=70, minwidth=55, anchor='center')
        self.result_tree.column('context', width=400, minwidth=150)

        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.result_tree.yview)
        self.result_tree.configure(yscrollcommand=sb.set)
        self.result_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        self.result_tree.bind('<<TreeviewSelect>>', self._on_result_select)

        paned.add(left, weight=1)

        # 右侧
        self.preview = PDFPreviewPanel(paned)
        paned.add(self.preview.outer, weight=2)

        # ---- 状态栏 ----
        bar = tk.Frame(main, bg="#F0F0F0", height=26)
        bar.pack(fill=tk.X, pady=(8, 0))
        bar.pack_propagate(False)
        self.status_var = tk.StringVar(value="  就绪")
        tk.Label(bar, textvariable=self.status_var, bg="#F0F0F0",
                 fg=COLOR['accent'], font=("Microsoft YaHei", 8)).pack(side=tk.LEFT, padx=8, pady=3)

    # ---- OCR 预加载 ----

    def _preload_rapidocr(self):
        self.rapidocr_status.config(text=" (加载中...)", fg=COLOR['warning'])

        def worker():
            try:
                engine = RapidOCREngine()
                self.msg_queue.put(('rapidocr_ready', engine))
            except Exception as e:
                self.msg_queue.put(('rapidocr_error', str(e)))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self._check_preload)

    def _check_preload(self):
        try:
            while True:
                msg = self.msg_queue.get_nowait()
                msg_type = msg[0]
                if msg_type == 'rapidocr_ready':
                    self.ocr_processors['rapidocr'] = msg[1]
                    self.rapidocr_status.config(text=" (已就绪)", fg=COLOR['success'])
                    self.status_var.set("  RapidOCR 就绪，可以开始使用")
                elif msg_type == 'rapidocr_error':
                    self.rapidocr_status.config(text=" (加载失败)", fg=COLOR['danger'])
                    self.status_var.set(f"  RapidOCR 加载失败: {msg[1]}")
                elif msg_type == 'easyocr_ready':
                    self.ocr_processors['easyocr'] = msg[1]
                    self.easyocr_status.config(text=" (已就绪)", fg=COLOR['success'])
                    self.status_var.set("  EasyOCR 就绪，可以开始使用")
                elif msg_type == 'easyocr_error':
                    self.easyocr_status.config(text=" (加载失败)", fg=COLOR['danger'])
                    messagebox.showerror("EasyOCR 初始化失败", msg[1])
                elif msg_type == 'progress':
                    current, total, text = msg[1], msg[2], msg[3]
                    percent = (current / total) * 100 if total > 0 else 0
                    self.progress_bar['value'] = percent
                    self.progress_var.set(f"  {text}")
                elif msg_type == 'done':
                    self.progress_bar['value'] = 100
                    total_pages = len(self.search_index.page_data)
                    self.progress_var.set(f"  识别完成！共 {total_pages} 页")
                    self.status_var.set(f"  已索引 {total_pages} 页，可以开始搜索")
                    self.is_processing = False
                elif msg_type == 'error':
                    messagebox.showerror("错误", f"识别失败: {msg[1]}")
                    self.progress_var.set("  识别失败")
                    self.is_processing = False
        except queue.Empty:
            pass

        self.root.after(100, self._check_preload)

    # ---- 事件 ----

    def _on_engine_change(self):
        key = self.engine_var.get()
        if key == 'easyocr' and 'easyocr' not in self.ocr_processors:
            self.easyocr_status.config(text=" (正在初始化...)", fg=COLOR['warning'])
            self.status_var.set("  正在初始化 EasyOCR（需联网下载模型，约170MB，仅首次）...")

            def worker():
                try:
                    engine = EasyOCREngine()
                    self.msg_queue.put(('easyocr_ready', engine))
                except Exception as e:
                    self.msg_queue.put(('easyocr_error', str(e)))

            threading.Thread(target=worker, daemon=True).start()

    def _get_current_ocr(self):
        key = self.engine_var.get()
        return self.ocr_processors.get(key)

    def _select_file(self):
        filepath = filedialog.askopenfilename(
            title="选择PDF文件",
            filetypes=[("PDF 文件", "*.pdf"), ("所有文件", "*.*")]
        )
        if filepath:
            self.file_var.set(filepath)
            self.pdf_path = filepath
            try:
                self.preview.load_pdf(filepath)
                self.preview.goto_page(0)
            except Exception:
                pass

    def _start_ocr(self):
        pdf_path = self.file_var.get().strip()
        if not pdf_path:
            messagebox.showwarning("提示", "请先选择PDF文件")
            return
        if not os.path.exists(pdf_path):
            messagebox.showerror("错误", f"文件不存在: {pdf_path}")
            return
        if self.is_processing:
            messagebox.showinfo("提示", "正在处理中，请稍候...")
            return

        key = self.engine_var.get()
        ocr = self._get_current_ocr()
        if ocr is None:
            if key == 'easyocr':
                messagebox.showwarning("提示", "EasyOCR 正在初始化，请等待就绪后再试")
            else:
                messagebox.showwarning("提示", "OCR引擎尚未就绪，请稍候...")
            return

        for item in self.result_tree.get_children():
            self.result_tree.delete(item)

        dpi = int(self.dpi_var.get())
        self.is_processing = True
        self.progress_bar['value'] = 0
        self.progress_var.set(f"  正在使用 {OCR_ENGINES[key].name} 识别图片...")

        self.pdf_path = pdf_path
        try:
            if not self.preview.doc or self.preview.doc.name != pdf_path:
                self.preview.load_pdf(pdf_path)
                self.preview.goto_page(0)
        except Exception:
            pass

        threading.Thread(target=self._ocr_worker, args=(pdf_path, dpi, ocr), daemon=True).start()

    def _ocr_worker(self, pdf_path, dpi, ocr):
        try:
            def progress_callback(current, total, msg):
                self.msg_queue.put(('progress', current, total, msg))
            self.search_index.build_index(pdf_path, ocr, dpi, progress_callback)
            self.msg_queue.put(('done', None))
        except Exception as e:
            self.msg_queue.put(('error', str(e)))

    def _do_search(self):
        keyword = self.keyword_var.get().strip()
        if not keyword:
            messagebox.showwarning("提示", "请输入搜索关键词")
            return
        if not self.search_index.page_data:
            messagebox.showwarning("提示", "请先识别PDF文件")
            return

        for item in self.result_tree.get_children():
            self.result_tree.delete(item)

        results = self.search_index.search(
            keyword,
            case_sensitive=self.case_var.get(),
            use_regex=self.regex_var.get()
        )

        if not results:
            self.status_var.set(f"  未找到「{keyword}」")
            return

        for r in results:
            page_text = f"第 {r['page']} 页"
            context = r['context'].replace('\n', ' ')
            self.result_tree.insert('', tk.END, values=(page_text, context))

        page_counts = {}
        for r in results:
            page_counts[r['page']] = page_counts.get(r['page'], 0) + 1

        summary_parts = [f"第{p}页({c}次)" for p, c in sorted(page_counts.items())]
        self.status_var.set(f"  找到 {len(results)} 处匹配，分布于: {', '.join(summary_parts)}")

    def _on_result_select(self, event):
        selection = self.result_tree.selection()
        if selection:
            item = self.result_tree.item(selection[0])
            page_text = item['values'][0]
            context = item['values'][1]
            m = re.search(r'(\d+)', page_text)
            if m:
                page_num = int(m.group(1)) - 1
                self.preview.goto_page(page_num)
            self.status_var.set(f"  已定位到 {page_text} | {context}")

    def run(self):
        self.root.mainloop()


# ============================================================
# 入口
# ============================================================

def main():
    app = PDFSearchApp()
    app.run()


if __name__ == '__main__':
    main()
