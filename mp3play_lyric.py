import os
import sys
import io

# pythonw.exe에서는 sys.stdout/stderr가 None이라 whisper/tqdm 등이 NoneType 에러를 냄.
# 모든 import보다 먼저 안전한 더미 스트림으로 교체.
if sys.stdout is None:
    sys.stdout = io.StringIO()
if sys.stderr is None:
    sys.stderr = io.StringIO()

# VLC DLL 경로 등록 (python-vlc는 임포트 시 libvlc.dll 필요)
for _vlc_dir in (
    r"C:\Program Files\VideoLAN\VLC",
    r"C:\Program Files (x86)\VideoLAN\VLC",
):
    if os.path.isdir(_vlc_dir):
        try:
            os.add_dll_directory(_vlc_dir)
        except Exception:
            pass
        os.environ["PATH"] = _vlc_dir + os.pathsep + os.environ.get("PATH", "")
        break

import time
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox
import pygame


def app_dir():
    """앱 리소스(golden/, icon.ico 등)가 있는 폴더.
    .exe(PyInstaller frozen)일 땐 sys.executable 위치, 아니면 .py 파일 위치."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

# ======================================================
# [과제 작성자]
# ======================================================
AUTHOR_NAME = "김준용"
STUDENT_ID = "2025340074"
DEPARTMENT = "국제학과(중국어)"


# =========================================================
# 가사 파일 파싱
# =========================================================
def load_lyrics(filename):
    """가사 파일 파싱.
    포맷:  가사문구, 시작초[, 박자패턴[, 종료초]]
        - 종료초 지정 시 그 시점에 노래가 끝나고 이후는 무음/연주 처리(중요!)
        - 미지정 시 다음 줄 시작을 종료로 사용
    """
    lyrics = []
    with open(filename, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2:
                continue
            text = parts[0]
            try:
                start = float(parts[1])
            except ValueError:
                continue
            rhythm = None
            if len(parts) >= 3 and parts[2]:
                try:
                    nums = [float(x) for x in parts[2].split()]
                    syl_n = sum(1 for ch in text if not ch.isspace())
                    if len(nums) == syl_n:
                        rhythm = nums
                except ValueError:
                    pass
            end = None
            if len(parts) >= 4 and parts[3]:
                try:
                    end = float(parts[3])
                except ValueError:
                    pass
            lyrics.append({"text": text, "start": start, "rhythm": rhythm, "end": end})
    return lyrics


# =========================================================
# 노래방 캔버스 - 3줄 뷰 (이전/현재/다음) + 음절 하이라이트
# =========================================================
class KaraokeCanvas:
    BG = "#0f0f1a"

    # 3슬롯: -1=지나간(위), 0=현재(중앙, 큼), 1=다음(아래)
    SLOT_RATIO = {-1: 0.20, 0: 0.50, 1: 0.80}
    SLOT_FONT = {
        -1: ("맑은 고딕", 14),
         0: ("맑은 고딕", 22, "bold"),
         1: ("맑은 고딕", 16),
    }
    SLOT_COLOR = {
        -1: "#7a8a7a",  # 지나간 (회녹)
         1: "#5d8cc4",  # 다음 (파랑)
    }
    # 현재 라인에서 음절 상태별 색
    CUR_DIM = "#9999cc"     # 아직 안 부른
    CUR_DONE = "#a6e3a1"    # 이미 부른 (초록)
    CUR_ACTIVE = "#ffffff"  # 현재 부르는 (흰색 강조)

    def __init__(self, parent, width=780, height=320):
        self.canvas = tk.Canvas(
            parent, width=width, height=height, bg=self.BG, highlightthickness=0
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_resize)
        self.w = width
        self.h = height

        # 라인별 데이터
        # [{ "text": str, "items": [canvas_id 또는 None], "syl_indices": [...], "x_widths": [...] }]
        self.lines = []
        self.current = -1
        self._anim_token = 0

    def _on_resize(self, event):
        self.w = event.width
        self.h = event.height
        if self.lines:
            self._snap_layout()

    def reset(self, lines_data):
        """lines_data: list of dict with 'text' key"""
        self.canvas.delete("all")
        self.lines = []
        for ld in lines_data:
            text = ld["text"]
            items = []
            for ch in text:
                if ch.isspace():
                    items.append(None)  # 공백은 위치만 차지
                else:
                    item = self.canvas.create_text(
                        0, -100, text=ch, fill=self.BG,
                        font=("맑은 고딕", 12), anchor="center",
                    )
                    items.append(item)
            self.lines.append({
                "text": text,
                "chars": list(text),
                "items": items,
            })
        self.current = -1
        self._snap_layout()

    def _slot_for(self, line_idx):
        if self.current < 0:
            # 시작 전: 0번 라인을 '다음' 위치에 보여줌
            if line_idx == 0:
                return 0  # 첫 라인은 미리 중앙에
            elif line_idx == 1:
                return 1
            else:
                return None
        diff = line_idx - self.current
        if diff in (-1, 0, 1):
            return diff
        return None

    def _layout_positions(self, line_idx, slot, font_obj):
        """해당 라인의 각 글자 x좌표(중심) 계산"""
        widths = []
        for ch in self.lines[line_idx]["chars"]:
            widths.append(font_obj.measure(ch) if ch != " " else font_obj.measure(" "))
        total = sum(widths)
        x0 = (self.w - total) / 2
        y = self.h * self.SLOT_RATIO[slot]
        positions = []
        cx = x0
        for w in widths:
            positions.append((cx + w / 2, y))
            cx += w
        return positions

    def _snap_layout(self):
        """현재 상태에 맞춰 모든 라인 즉시 배치"""
        for i, line in enumerate(self.lines):
            slot = self._slot_for(i)
            if slot is None:
                # 화면 밖으로
                for item in line["items"]:
                    if item is not None:
                        self.canvas.coords(item, -1000, -1000)
                continue
            font_tup = self.SLOT_FONT[slot]
            font_obj = tkfont.Font(family=font_tup[0], size=font_tup[1],
                                   weight=font_tup[2] if len(font_tup) > 2 else "normal")
            positions = self._layout_positions(i, slot, font_obj)
            color = self._color_for(slot, "dim")
            for j, item in enumerate(line["items"]):
                if item is None:
                    continue
                cx, cy = positions[j]
                self.canvas.coords(item, cx, cy)
                self.canvas.itemconfigure(item, font=font_tup, fill=color)

    def _color_for(self, slot, status):
        if slot == 0:
            if status == "active":
                return self.CUR_ACTIVE
            elif status == "done":
                return self.CUR_DONE
            else:
                return self.CUR_DIM
        return self.SLOT_COLOR.get(slot, self.BG)

    def scroll_to(self, new_current):
        """현재 라인을 new_current로 변경하면서 부드럽게 스크롤"""
        if new_current == self.current:
            return
        old_current = self.current
        self._anim_token += 1
        token = self._anim_token

        # 모든 관련 라인의 시작/목표 좌표 + 폰트 + 색
        old_state = {}
        for i in range(len(self.lines)):
            old_slot = self._slot_for(i)
            if old_slot is not None:
                old_font = self.SLOT_FONT[old_slot]
                old_state[i] = old_slot

        self.current = new_current

        # 목표 상태 계산 + 즉시 폰트/색은 새 슬롯 기준으로 변경(드라마틱)
        target_positions = {}  # line_idx -> [(x, y), ...]
        for i, line in enumerate(self.lines):
            slot = self._slot_for(i)
            if slot is None:
                # 화면 밖으로 이동
                target_positions[i] = [(-1000, -1000)] * len(line["items"])
                continue
            font_tup = self.SLOT_FONT[slot]
            font_obj = tkfont.Font(
                family=font_tup[0], size=font_tup[1],
                weight=font_tup[2] if len(font_tup) > 2 else "normal",
            )
            positions = self._layout_positions(i, slot, font_obj)
            target_positions[i] = positions
            # 폰트/색 즉시 적용
            color = self._color_for(slot, "dim")
            for item in line["items"]:
                if item is not None:
                    self.canvas.itemconfigure(item, font=font_tup, fill=color)

        # 시작 좌표 저장
        start_positions = {}
        for i, line in enumerate(self.lines):
            start_positions[i] = []
            for item in line["items"]:
                if item is None:
                    start_positions[i].append(None)
                    continue
                xy = self.canvas.coords(item)
                if xy:
                    start_positions[i].append((xy[0], xy[1]))
                else:
                    start_positions[i].append((-1000, -1000))

        duration = 0.4
        start_t = time.time()

        def step():
            if token != self._anim_token:
                return
            p = min((time.time() - start_t) / duration, 1.0)
            eased = 1 - (1 - p) ** 3
            for i, line in enumerate(self.lines):
                tgts = target_positions[i]
                starts = start_positions[i]
                for j, item in enumerate(line["items"]):
                    if item is None:
                        continue
                    sx, sy = starts[j]
                    tx, ty = tgts[j]
                    nx = sx + (tx - sx) * eased
                    ny = sy + (ty - sy) * eased
                    self.canvas.coords(item, nx, ny)
            if p < 1.0:
                self.canvas.after(16, step)

        step()

    def highlight_syllable(self, line_idx, char_idx):
        """현재 라인의 char_idx 음절을 active 상태로, 이전 음절은 done으로"""
        if line_idx != self.current:
            return
        line = self.lines[line_idx]
        # 모든 음절 색 갱신
        for j, item in enumerate(line["items"]):
            if item is None:
                continue
            if j < char_idx:
                self.canvas.itemconfigure(item, fill=self.CUR_DONE)
            elif j == char_idx:
                self.canvas.itemconfigure(item, fill=self.CUR_ACTIVE)
            else:
                self.canvas.itemconfigure(item, fill=self.CUR_DIM)

    def finish_line(self, line_idx):
        """라인의 모든 음절을 done(다 부른 상태)으로"""
        if line_idx >= len(self.lines):
            return
        for item in self.lines[line_idx]["items"]:
            if item is not None:
                # 현재 라인이면 done, 다른 슬롯이면 그 슬롯 색
                slot = self._slot_for(line_idx)
                if slot == 0:
                    self.canvas.itemconfigure(item, fill=self.CUR_DONE)


# =========================================================
# 메인 앱
# =========================================================
class MP3LyricPlayer:
    BG = "#1e1e2e"
    PANEL = "#2a2a40"
    TEXT_BG = "#181825"
    ACCENT = "#7aa2f7"
    HIGHLIGHT = "#f7768e"
    TEXT = "#cdd6f4"
    SUBTEXT = "#a6adc8"

    def __init__(self, root):
        self.root = root
        self.root.title("MP3 Player with Lyrics")
        self.root.geometry("960x720")
        self.root.configure(bg=self.BG)
        self.root.resizable(False, False)

        icon_path = os.path.join(app_dir(), "icon.ico")
        if os.path.exists(icon_path):
            try:
                self.root.iconbitmap(icon_path)
            except Exception:
                pass

        pygame.mixer.init()

        self.mp3_path = tk.StringVar(value="music.mp3")
        self.lyric_path = tk.StringVar(value="lyric.txt")
        self.is_playing = False
        self.start_time = 0.0
        self.lyric_thread = None
        self.stop_flag = threading.Event()
        self.song_duration = 0.0
        self.all_lyrics_window = None
        # 골든 영상 모드 상태
        self.golden_mode = False
        self.vlc_instance = None
        self.vlc_player = None
        self.golden_use_original = False  # False=KJY, True=원본
        self._golden_resync_done = False  # 세션 내 한 번만 묻기
        self._normal_geometry = "960x720"
        self._golden_geometry = "1200x1100"

        self._build_ui()

    # ---------------- UI ----------------
    def _build_ui(self):
        header = tk.Frame(self.root, bg=self.PANEL, padx=20, pady=15)
        header.pack(fill="x", padx=15, pady=(15, 10))
        tk.Label(
            header, text="♪  MP3 음악 + 노래방 가사 플레이어  ♪",
            font=("맑은 고딕", 16, "bold"),
            fg=self.ACCENT, bg=self.PANEL,
        ).pack(anchor="w")
        tk.Label(
            header,
            text=f"[과제 작성자]   이름: {AUTHOR_NAME}    학번: {STUDENT_ID}    학과: {DEPARTMENT}",
            font=("맑은 고딕", 10), fg=self.SUBTEXT, bg=self.PANEL,
        ).pack(anchor="w", pady=(6, 0))

        self.file_frame = tk.Frame(self.root, bg=self.PANEL, padx=20, pady=15)
        self.file_frame.pack(fill="x", padx=15, pady=5)
        self._make_file_row(self.file_frame, "MP3 파일", self.mp3_path, self._browse_mp3, 0)
        self._make_file_row(self.file_frame, "가사 파일(TXT)", self.lyric_path, self._browse_lyric, 1)

        ctrl = tk.Frame(self.root, bg=self.BG)
        ctrl.pack(pady=8)
        self.play_btn = tk.Button(
            ctrl, text="▶  재생", font=("맑은 고딕", 12, "bold"),
            bg=self.ACCENT, fg="#1e1e2e", activebackground="#89b4fa",
            relief="flat", width=11, cursor="hand2", command=self.play,
        )
        self.play_btn.grid(row=0, column=0, padx=6, ipady=4)
        self.stop_btn = tk.Button(
            ctrl, text="■  정지", font=("맑은 고딕", 12, "bold"),
            bg=self.HIGHLIGHT, fg="#1e1e2e", activebackground="#eba0ac",
            relief="flat", width=11, cursor="hand2",
            command=self.stop, state="disabled",
        )
        self.stop_btn.grid(row=0, column=1, padx=6, ipady=4)
        self.all_btn = tk.Button(
            ctrl, text="📜  전체가사보기", font=("맑은 고딕", 11),
            bg="#a6e3a1", fg="#1e1e2e", activebackground="#94d68f",
            relief="flat", width=15, cursor="hand2",
            command=self.show_all_lyrics,
        )
        self.all_btn.grid(row=0, column=2, padx=6, ipady=4)
        self.sync_btn = tk.Button(
            ctrl, text="🎵  자동 박자맞춤", font=("맑은 고딕", 11),
            bg="#fab387", fg="#1e1e2e", activebackground="#f9c19a",
            relief="flat", width=15, cursor="hand2",
            command=self.run_auto_sync,
        )
        self.sync_btn.grid(row=0, column=3, padx=6, ipady=4)
        self.whisper_btn = tk.Button(
            ctrl, text="🎤  Whisper 정밀 동기화", font=("맑은 고딕", 11),
            bg="#cba6f7", fg="#1e1e2e", activebackground="#b4befe",
            relief="flat", width=20, cursor="hand2",
            command=self.run_whisper_sync,
        )
        self.whisper_btn.grid(row=0, column=4, padx=6, ipady=4)
        # 두 번째 버튼 줄
        self.golden_btn = tk.Button(
            ctrl, text="🎬  AI(MyVoice2) 골든영상 가사듣기",
            font=("맑은 고딕", 11, "bold"),
            bg="#f9e2af", fg="#1e1e2e", activebackground="#fab387",
            relief="flat", cursor="hand2",
            command=self.toggle_golden_mode,
        )
        self.golden_btn.grid(row=1, column=0, columnspan=4, padx=6, pady=(8, 0), ipady=5, sticky="we")

        self.original_btn = tk.Button(
            ctrl, text="🎤  오리지날로 전환",
            font=("맑은 고딕", 11, "bold"),
            bg="#94e2d5", fg="#1e1e2e", activebackground="#74c7ec",
            relief="flat", cursor="hand2",
            command=self.toggle_original_audio,
            state="disabled",  # 골든모드 켜졌을 때만 활성
        )
        self.original_btn.grid(row=1, column=4, padx=6, pady=(8, 0), ipady=5, sticky="we")

        self.status_var = tk.StringVar(value="대기 중...")
        tk.Label(
            self.root, textvariable=self.status_var,
            font=("맑은 고딕", 10), fg=self.SUBTEXT, bg=self.BG,
        ).pack(pady=(4, 2))

        self.progress_canvas = tk.Canvas(
            self.root, height=6, bg=self.PANEL, highlightthickness=0
        )
        self.progress_canvas.pack(fill="x", padx=15, pady=(0, 8))
        self._progress_bar = self.progress_canvas.create_rectangle(
            0, 0, 0, 6, fill=self.ACCENT, width=0
        )

        # 비디오 영역 (골든 모드 전용; 기본은 숨김)
        self.video_outer = tk.Frame(self.root, bg=self.PANEL, padx=10, pady=8)
        self.video_label = tk.Label(
            self.video_outer, text="🎬 골든영상",
            font=("맑은 고딕", 11, "bold"),
            fg=self.ACCENT, bg=self.PANEL,
        )
        self.video_label.pack(anchor="w", pady=(0, 5))
        self.video_frame = tk.Frame(
            self.video_outer, bg="#000000", width=1100, height=420,
            highlightthickness=2, highlightbackground=self.ACCENT,
        )
        self.video_frame.pack(fill="both", expand=False)
        self.video_frame.pack_propagate(False)
        # 처음에는 outer를 pack하지 않음

        self.kara_frame = tk.Frame(self.root, bg=self.PANEL, padx=10, pady=10)
        self.kara_frame.pack(fill="both", expand=True, padx=15, pady=(5, 15))
        tk.Label(
            self.kara_frame, text="♬ 가사 (KARAOKE) ♬",
            font=("맑은 고딕", 11, "bold"),
            fg=self.ACCENT, bg=self.PANEL,
        ).pack(anchor="w", pady=(0, 5))
        self.karaoke = KaraokeCanvas(self.kara_frame, width=800, height=320)

    def _make_file_row(self, parent, label, var, browse_cmd, row):
        tk.Label(
            parent, text=label, font=("맑은 고딕", 10, "bold"),
            fg=self.TEXT, bg=self.PANEL, width=14, anchor="w",
        ).grid(row=row, column=0, sticky="w", pady=4)
        tk.Entry(
            parent, textvariable=var, font=("맑은 고딕", 10),
            bg=self.TEXT_BG, fg=self.TEXT, insertbackground=self.TEXT,
            relief="flat", width=50,
        ).grid(row=row, column=1, sticky="we", padx=8, pady=4, ipady=5)
        tk.Button(
            parent, text="찾아보기", font=("맑은 고딕", 9),
            bg=self.ACCENT, fg="#1e1e2e", relief="flat",
            cursor="hand2", command=browse_cmd,
        ).grid(row=row, column=2, padx=4, pady=4, ipadx=6, ipady=2)
        parent.grid_columnconfigure(1, weight=1)

    def _browse_mp3(self):
        path = filedialog.askopenfilename(
            title="MP3 파일 선택",
            filetypes=[("MP3 파일", "*.mp3"), ("모든 파일", "*.*")],
        )
        if path:
            self.mp3_path.set(path)

    def _browse_lyric(self):
        path = filedialog.askopenfilename(
            title="가사 파일 선택",
            filetypes=[("텍스트 파일", "*.txt"), ("모든 파일", "*.*")],
        )
        if path:
            self.lyric_path.set(path)

    # ---------------- 전체가사보기 ----------------
    def show_all_lyrics(self):
        # 이미 열려 있으면 앞으로
        if self.all_lyrics_window is not None and self.all_lyrics_window.winfo_exists():
            self.all_lyrics_window.lift()
            self.all_lyrics_window.focus_force()
            return
        # 골든 모드면 골든 가사 사용
        if self.golden_mode:
            base = app_dir()
            lyric = os.path.join(base, "golden", "golden_lyric.txt")
        else:
            lyric = self.lyric_path.get().strip()
        if not os.path.exists(lyric):
            messagebox.showerror("오류", f"가사 파일을 찾을 수 없습니다.\n{lyric}")
            return
        try:
            lyrics = load_lyrics(lyric)
        except Exception as e:
            messagebox.showerror("오류", f"가사 파일 로딩 실패: {e}")
            return

        win = tk.Toplevel(self.root)
        win.title("전체 가사")
        win.geometry("520x560")
        win.configure(bg=self.BG)
        try:
            icon_path = os.path.join(app_dir(), "icon.ico")
            if os.path.exists(icon_path):
                win.iconbitmap(icon_path)
        except Exception:
            pass
        self.all_lyrics_window = win

        tk.Label(
            win, text="♬ 전체 가사 ♬",
            font=("맑은 고딕", 16, "bold"),
            fg=self.ACCENT, bg=self.BG,
        ).pack(pady=(15, 5))

        text_frame = tk.Frame(win, bg=self.PANEL, padx=15, pady=15)
        text_frame.pack(fill="both", expand=True, padx=20, pady=(5, 15))

        scrollbar = tk.Scrollbar(text_frame)
        scrollbar.pack(side="right", fill="y")

        text_widget = tk.Text(
            text_frame, font=("맑은 고딕", 14),
            bg=self.TEXT_BG, fg=self.TEXT,
            relief="flat", padx=15, pady=15, wrap="word",
            yscrollcommand=scrollbar.set,
        )
        text_widget.pack(fill="both", expand=True)
        scrollbar.configure(command=text_widget.yview)

        text_widget.tag_configure("time", foreground=self.ACCENT, font=("맑은 고딕", 11))
        text_widget.tag_configure("body", foreground=self.TEXT, font=("맑은 고딕", 14, "bold"))

        for i, item in enumerate(lyrics, start=1):
            text_widget.insert("end", f"  [{int(item['start']):02d}초] ", ("time",))
            text_widget.insert("end", f"{item['text']}\n", ("body",))
            text_widget.insert("end", "\n")
        text_widget.configure(state="disabled")

        tk.Button(
            win, text="닫기", font=("맑은 고딕", 11),
            bg=self.HIGHLIGHT, fg="#1e1e2e",
            relief="flat", width=12, cursor="hand2",
            command=win.destroy,
        ).pack(pady=(0, 15), ipady=3)

        win.protocol("WM_DELETE_WINDOW", lambda: self._close_all_lyrics(win))

    def _close_all_lyrics(self, win):
        self.all_lyrics_window = None
        win.destroy()

    # ---------------- 자동 박자맞춤 ----------------
    def run_auto_sync(self):
        mp3 = self.mp3_path.get().strip()
        lyric = self.lyric_path.get().strip()
        if not os.path.exists(mp3) or not os.path.exists(lyric):
            messagebox.showerror("오류", "MP3와 가사 파일을 먼저 지정하세요.")
            return
        if not messagebox.askyesno(
            "자동 박자맞춤",
            "음악의 음향 onset(소리 시작점)을 자동 검출해서\n"
            "각 절의 시작 시각을 자동 보정합니다.\n\n"
            f"원본은 {os.path.basename(lyric)}.bak으로 백업됩니다.\n진행할까요?",
        ):
            return
        self.sync_btn.configure(state="disabled", text="🎵  분석 중...")
        self.root.update()
        import sys, io, traceback
        old_out, old_err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = io.StringIO(), io.StringIO()
        try:
            import importlib, auto_sync
            importlib.reload(auto_sync)
            auto_sync.auto_sync(mp3, lyric)
            self.sync_btn.configure(state="normal", text="🎵  자동 박자맞춤")
            messagebox.showinfo(
                "완료",
                "자동 박자맞춤이 완료되었습니다.\n"
                "▶ 재생 버튼을 눌러 확인하세요.",
            )
        except ImportError:
            self.sync_btn.configure(state="normal", text="🎵  자동 박자맞춤")
            messagebox.showerror(
                "오류",
                "librosa 라이브러리가 필요합니다.\n명령창에서:\n  pip install librosa",
            )
        except Exception as e:
            self.sync_btn.configure(state="normal", text="🎵  자동 박자맞춤")
            tb = traceback.format_exc()
            messagebox.showerror("오류", f"자동 박자맞춤 실패:\n{e}\n\n{tb}")
        finally:
            sys.stdout, sys.stderr = old_out, old_err

    def run_whisper_sync(self):
        """Whisper로 정밀 동기화. 골든 모드면 영어 멀티앵커, 아니면 한국어 음절 동기화."""
        # 골든 모드 분기 ===========
        if self.golden_mode:
            if not messagebox.askyesno(
                "영어 정밀 동기화 (골든)",
                "골든은 98% 영어 곡입니다.\n\n"
                "Whisper(언어=영어, medium 모델)로 영상 음성을 인식해\n"
                "다중 앵커 기반으로 가사 박자를 재동기화합니다.\n"
                "1~2분 소요됩니다. 진행할까요?",
            ):
                return
            self._run_golden_resync_in_thread()
            return

        # 일반(산토끼) 모드 ========
        mp3 = self.mp3_path.get().strip()
        lyric = self.lyric_path.get().strip()
        if not os.path.exists(mp3) or not os.path.exists(lyric):
            messagebox.showerror("오류", "MP3와 가사 파일을 먼저 지정하세요.")
            return
        if not messagebox.askyesno(
            "Whisper 정밀 동기화",
            "OpenAI Whisper(medium 모델)로 한국어 음성을 인식해서\n"
            "각 절의 시작 시각과 음절 단위 박자 패턴을 자동 생성합니다.\n\n"
            "처음 실행 시 모델 다운로드(~1.4GB)가 필요할 수 있습니다.\n"
            "분석에 30초~1분 정도 걸립니다.\n\n"
            f"원본은 {os.path.basename(lyric)}.bak으로 백업됩니다.\n진행할까요?",
        ):
            return

        self.whisper_btn.configure(state="disabled", text="🎤  분석 중...")
        self.root.update()

        def worker():
            # pythonw.exe로 실행 시 stdout/stderr가 비정상일 수 있어 리다이렉트
            import sys, io, traceback
            old_out, old_err = sys.stdout, sys.stderr
            buf_out, buf_err = io.StringIO(), io.StringIO()
            sys.stdout, sys.stderr = buf_out, buf_err
            try:
                import importlib
                import whisper_sync
                importlib.reload(whisper_sync)  # 최신 코드 보장
                whisper_sync.whisper_sync(mp3, lyric, model_size="medium")
                self.root.after(0, self._whisper_done, True, None)
            except ImportError as e:
                self.root.after(0, self._whisper_done, False,
                                f"whisper-timestamped 미설치:\n  pip install whisper-timestamped auditok\n\n{e}")
            except Exception as e:
                tb = traceback.format_exc()
                err_log = buf_err.getvalue()
                # 에러 로그 파일에도 저장 (디버깅용)
                try:
                    with open("whisper_error.log", "w", encoding="utf-8") as f:
                        f.write(f"Exception: {e}\n\n[traceback]\n{tb}\n[stderr]\n{err_log}")
                except Exception:
                    pass
                self.root.after(0, self._whisper_done, False,
                                f"{e}\n\n[traceback]\n{tb[-1500:]}\n\n전체 로그: whisper_error.log")
            finally:
                sys.stdout, sys.stderr = old_out, old_err

        threading.Thread(target=worker, daemon=True).start()

    def _whisper_done(self, ok, err):
        self.whisper_btn.configure(state="normal", text="🎤  Whisper 정밀 동기화")
        if ok:
            messagebox.showinfo(
                "완료",
                "Whisper 정밀 동기화 완료!\n"
                "▶ 재생 버튼을 눌러 확인하세요.",
            )
        else:
            messagebox.showerror("오류", f"Whisper 동기화 실패:\n{err}")

    # ---------------- 골든 영상 모드 ----------------
    def toggle_golden_mode(self):
        if self.golden_mode:
            self.stop_golden_mode()
        else:
            self.start_golden_mode()

    def _run_golden_resync_in_thread(self):
        """golden/resync_golden.py를 별도 스레드에서 실행"""
        self.whisper_btn.configure(state="disabled", text="⏳  영어 동기화 중...")
        self.root.update()

        def worker():
            import sys, io, traceback
            old_out, old_err = sys.stdout, sys.stderr
            sys.stdout, sys.stderr = io.StringIO(), io.StringIO()
            ok, err = False, None
            try:
                base = app_dir()
                golden_dir = os.path.join(base, "golden")
                if golden_dir not in sys.path:
                    sys.path.insert(0, golden_dir)
                import importlib
                import resync_golden
                importlib.reload(resync_golden)
                resync_golden.main()
                ok = True
            except Exception:
                err = traceback.format_exc()
            finally:
                sys.stdout, sys.stderr = old_out, old_err
            self.root.after(0, self._golden_resync_done_cb, ok, err)

        threading.Thread(target=worker, daemon=True).start()

    def _golden_resync_done_cb(self, ok, err):
        self.whisper_btn.configure(state="normal", text="🎤  Whisper 정밀 동기화")
        if ok:
            messagebox.showinfo(
                "완료",
                "영어 정밀 동기화 완료!\ngolden/golden_lyric.txt가 갱신되었습니다.\n"
                "▶ '골든영상 종료' 후 다시 실행하면 새 박자가 적용됩니다.",
            )
        else:
            messagebox.showerror("오류",
                f"영어 동기화 실패:\n{err[-1500:] if err else ''}")

    def _golden_video_path(self):
        base = app_dir()
        if self.golden_use_original:
            return os.path.join(base, "golden", "golden_video_original.mp4")
        return os.path.join(base, "golden", "golden_video.mp4")

    def _golden_lyric_path(self):
        base = app_dir()
        if self.golden_use_original:
            p = os.path.join(base, "golden", "golden_lyric_original.txt")
            if os.path.exists(p):
                return p
        return os.path.join(base, "golden", "golden_lyric.txt")

    def start_golden_mode(self):
        if self.is_playing:
            messagebox.showinfo("안내", "먼저 정지(■)한 후 다시 시도하세요.")
            return
        base = app_dir()

        self.golden_use_original = False  # 시작은 항상 KJY 보이스
        video_path = self._golden_video_path()
        lyric_path = os.path.join(base, "golden", "golden_lyric.txt")
        if not os.path.exists(video_path) or not os.path.exists(lyric_path):
            messagebox.showerror(
                "오류",
                "골든 파일을 찾을 수 없습니다.\n"
                "필요: golden/golden_video.mp4, golden/golden_lyric.txt",
            )
            return

        # VLC lazy 초기화
        if self.vlc_instance is None:
            try:
                import vlc
                self.vlc_instance = vlc.Instance("--no-video-title-show", "--quiet")
                self.vlc_player = self.vlc_instance.media_player_new()
            except Exception as e:
                messagebox.showerror(
                    "오류",
                    f"VLC 초기화 실패. VLC가 설치되어 있는지 확인하세요.\n{e}",
                )
                return

        # 가사 로드
        try:
            lyrics = load_lyrics(lyric_path)
        except Exception as e:
            messagebox.showerror("오류", f"가사 파일 로딩 실패: {e}")
            return

        # 창 크기 확장 + 위쪽 파일선택 영역 숨김 + 비디오 영역 표시
        self.root.geometry(self._golden_geometry)
        self.file_frame.pack_forget()
        self.video_outer.pack(
            fill="x", padx=15, pady=(5, 0), before=self.kara_frame
        )
        self.root.update_idletasks()

        # VLC에 비디오 프레임 핸들 지정 + 미디어 로드 + 재생
        media = self.vlc_instance.media_new(video_path)
        self.vlc_player.set_media(media)
        try:
            self.vlc_player.set_hwnd(self.video_frame.winfo_id())
        except Exception:
            pass
        self.vlc_player.play()
        # VLC가 미디어 길이 파악할 시간을 잠깐 줌
        self.root.after(300, self._golden_after_play_started, lyrics)

        self.golden_mode = True
        self.is_playing = True
        self.stop_flag.clear()
        self.golden_btn.configure(text="⏹  골든영상 종료")
        self.original_btn.configure(state="normal", text="🎤  오리지날로 전환")
        self.play_btn.configure(state="disabled")
        self.stop_btn.configure(state="disabled")

    def _golden_after_play_started(self, lyrics):
        # 길이 가져오기 (ms)
        try:
            length_ms = self.vlc_player.get_length()
            if length_ms <= 0:
                # 다시 한 번 시도
                self.root.after(200, self._golden_after_play_started, lyrics)
                return
            self.song_duration = length_ms / 1000.0
        except Exception:
            self.song_duration = 180.0  # fallback

        # KARAOKE 캔버스에 가사 채우기
        self.karaoke.reset(lyrics)

        # 진행상태 갱신 + 가사 동기화 스레드
        self.start_time = time.time()
        self.root.after(50, self._update_progress)
        self.lyric_thread = threading.Thread(
            target=self._show_lyrics_worker, args=(lyrics,), daemon=True
        )
        self.lyric_thread.start()

    def stop_golden_mode(self):
        self.stop_flag.set()
        try:
            if self.vlc_player is not None:
                self.vlc_player.stop()
        except Exception:
            pass
        try:
            self.video_outer.pack_forget()
        except Exception:
            pass
        # 파일선택 영역 복귀
        try:
            self.file_frame.pack(fill="x", padx=15, pady=5,
                                 after=self.root.winfo_children()[0])
        except Exception:
            self.file_frame.pack(fill="x", padx=15, pady=5)
        self.root.geometry(self._normal_geometry)
        self.golden_mode = False
        self.is_playing = False
        self.golden_use_original = False
        self.golden_btn.configure(text="🎬  AI(MyVoice2) 골든영상 가사듣기")
        self.original_btn.configure(state="disabled", text="🎤  오리지날로 전환")
        self.play_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.status_var.set("대기 중...")

    def toggle_original_audio(self):
        """KJY ↔ Original 영상/음성 전환 (현재 재생 시각 유지, 가사도 해당 모드용 재로드)"""
        if not self.golden_mode or self.vlc_player is None:
            return
        try:
            cur_ms = max(0, self.vlc_player.get_time())
        except Exception:
            cur_ms = 0
        # 토글
        self.golden_use_original = not self.golden_use_original
        new_video = self._golden_video_path()
        new_lyric = self._golden_lyric_path()
        if not os.path.exists(new_video):
            messagebox.showerror("오류", f"파일 없음:\n{new_video}")
            self.golden_use_original = not self.golden_use_original
            return

        # 1) 가사 worker 중단
        self.stop_flag.set()
        # 2) 새 가사 로드
        try:
            new_lyrics = load_lyrics(new_lyric)
        except Exception as e:
            messagebox.showerror("오류", f"가사 파일 로딩 실패: {e}")
            return

        # 3) 미디어 교체
        try:
            self.vlc_player.stop()
        except Exception:
            pass
        media = self.vlc_instance.media_new(new_video)
        self.vlc_player.set_media(media)
        try:
            self.vlc_player.set_hwnd(self.video_frame.winfo_id())
        except Exception:
            pass
        self.vlc_player.play()

        # 4) 비디오 재생 시작 후 시각 이동 + KARAOKE 재초기화 + 새 worker 시작
        def _post_switch():
            try:
                self.vlc_player.set_time(int(cur_ms))
            except Exception:
                pass
            self.karaoke.reset(new_lyrics)
            self.stop_flag.clear()
            self.start_time = time.time()
            self.lyric_thread = threading.Thread(
                target=self._show_lyrics_worker, args=(new_lyrics,), daemon=True
            )
            self.lyric_thread.start()
        self.root.after(500, _post_switch)

        if self.golden_use_original:
            self.original_btn.configure(text="🎤  김준용 보이스로 전환", bg="#f7768e")
            self.video_label.configure(text="🎬 골든영상 (Original Huntrix)")
        else:
            self.original_btn.configure(text="🎤  오리지날로 전환", bg="#94e2d5")
            self.video_label.configure(text="🎬 골든영상 (AI MyVoice2 김준용)")

    # ---------------- 진행 / 타이밍 ----------------
    def _elapsed(self):
        # 골든 모드: VLC 시간 기준
        if self.golden_mode and self.vlc_player is not None:
            try:
                ms = self.vlc_player.get_time()
                if ms >= 0:
                    return ms / 1000.0
            except Exception:
                pass
            return time.time() - self.start_time
        # 일반 모드: pygame 시간 기준
        try:
            ms = pygame.mixer.music.get_pos()
            if ms >= 0:
                return ms / 1000.0
        except Exception:
            pass
        return time.time() - self.start_time

    def _sleep_with_check(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_flag.is_set():
                return
            time.sleep(min(0.03, max(0.0, end - time.time())))

    def _update_progress(self):
        if not self.is_playing:
            return
        elapsed = self._elapsed()
        if self.song_duration > 0:
            ratio = min(elapsed / self.song_duration, 1.0)
            w = self.progress_canvas.winfo_width()
            self.progress_canvas.coords(self._progress_bar, 0, 0, int(w * ratio), 6)
        m, s = divmod(int(elapsed), 60)
        tm, ts = divmod(int(self.song_duration), 60)
        self.status_var.set(f"♪ 재생 중  {m:02d}:{s:02d} / {tm:02d}:{ts:02d}")
        if self.song_duration > 0 and elapsed >= self.song_duration:
            self.stop()
            return
        self.root.after(120, self._update_progress)

    def _show_lyrics_worker(self, lyrics):
        """라인별로 등장 + 음절별 하이라이트"""
        for i, ld in enumerate(lyrics):
            if self.stop_flag.is_set():
                return
            line_start = ld["start"]
            # 명시 종료가 있으면 그것을 사용 (악기 연주 구간 제외)
            if ld.get("end") is not None:
                line_end = ld["end"]
            elif i + 1 < len(lyrics):
                line_end = lyrics[i + 1]["start"]
            else:
                line_end = max(line_start + 5, self.song_duration)
            line_dur = line_end - line_start
            text = ld["text"]
            rhythm = ld["rhythm"]

            # 라인 시작 시각까지 대기
            wait = line_start - self._elapsed()
            if wait > 0:
                self._sleep_with_check(wait)
            if self.stop_flag.is_set():
                return

            # 라인을 현재 슬롯으로 스크롤
            self.root.after(0, self.karaoke.scroll_to, i)

            # 음절(공백 제외) 인덱스
            syl_indices = [j for j, ch in enumerate(text) if not ch.isspace()]
            if not syl_indices:
                continue

            if rhythm and len(rhythm) == len(syl_indices):
                total = sum(rhythm)
                offsets = [0.0]
                for r in rhythm:
                    offsets.append(offsets[-1] + r * line_dur / total)
            else:
                per = line_dur / len(syl_indices)
                offsets = [k * per for k in range(len(syl_indices) + 1)]

            for k, j in enumerate(syl_indices):
                target = line_start + offsets[k]
                wait = target - self._elapsed()
                if wait > 0:
                    self._sleep_with_check(wait)
                if self.stop_flag.is_set():
                    return
                self.root.after(0, self.karaoke.highlight_syllable, i, j)

            # 라인 끝 시점에 마무리
            wait = line_end - self._elapsed()
            if wait > 0:
                self._sleep_with_check(wait)
            self.root.after(0, self.karaoke.finish_line, i)

    # ---------------- 재생 / 정지 ----------------
    def play(self):
        if self.is_playing:
            return
        mp3 = self.mp3_path.get().strip()
        lyric = self.lyric_path.get().strip()
        if not os.path.exists(mp3):
            messagebox.showerror("오류", f"MP3 파일을 찾을 수 없습니다.\n{mp3}")
            return
        if not os.path.exists(lyric):
            messagebox.showerror("오류", f"가사 파일을 찾을 수 없습니다.\n{lyric}")
            return
        try:
            lyrics = load_lyrics(lyric)
            self.song_duration = pygame.mixer.Sound(mp3).get_length()
            pygame.mixer.music.load(mp3)
            pygame.mixer.music.play()
        except Exception as e:
            messagebox.showerror("오류", f"재생 실패: {e}")
            return

        self.karaoke.reset(lyrics)

        self.is_playing = True
        self.stop_flag.clear()
        self.start_time = time.time()
        self.play_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.root.after(50, self._update_progress)

        self.lyric_thread = threading.Thread(
            target=self._show_lyrics_worker, args=(lyrics,), daemon=True
        )
        self.lyric_thread.start()

    def stop(self):
        if not self.is_playing:
            return
        self.stop_flag.set()
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
        self.is_playing = False
        self.status_var.set("재생 정지됨")
        self.play_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")

    def on_close(self):
        self.stop_flag.set()
        try:
            pygame.mixer.music.stop()
            pygame.mixer.quit()
        except Exception:
            pass
        try:
            if self.vlc_player is not None:
                self.vlc_player.stop()
            if self.vlc_instance is not None:
                self.vlc_instance.release()
        except Exception:
            pass
        self.root.destroy()


def main():
    root = tk.Tk()
    app = MP3LyricPlayer(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
