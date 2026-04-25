"""
GIF Creator - a comprehensive GUI application for creating GIFs
Features: 1. Video to GIF conversion with trimming, speed, FPS, resize, and quality controls
2. Images to GIF stitching with reordering, frame duration, and resize controls
"""

# Patch importlib.metadata for PyInstaller frozen apps - must be first!
def _patch_importlib_metadata():
    try:
        import importlib.metadata
        original_distribution = importlib.metadata.distribution
        original_version = importlib.metadata.version
        
        def patched_distribution(name):
            try:
                return original_distribution(name)
            except importlib.metadata.PackageNotFoundError:
                if name in ('imageio', 'imageio-ffmpeg', 'numpy', 'Pillow', 'opencv-python'):
                    from unittest.mock import MagicMock
                    dist = MagicMock()
                    dist.metadata = {'Name': name, 'Version': '1.0.0'}
                    dist.read_text.return_value = ''
                    dist.locate_file.return_value = MagicMock()
                    dist.locate_file.return_value.__fspath__ = lambda: ''
                    return dist
                raise
        
        def patched_version(name):
            try:
                return original_version(name)
            except importlib.metadata.PackageNotFoundError:
                if name in ('imageio', 'imageio-ffmpeg', 'numpy', 'Pillow', 'opencv-python'):
                    return '1.0.0'
                raise
        
        importlib.metadata.distribution = patched_distribution
        importlib.metadata.version = patched_version
    except:
        pass

_patch_importlib_metadata()

import os
import sys
import threading
import tempfile
import shutil
from pathlib import Path
from tkinter import filedialog, messagebox
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageTk, ImageSequence, ImageDraw
import cv2
import imageio


# ──────────────────────────────────────────────
# Theme & Appearance
# ──────────────────────────────────────────────
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

PREVIEW_SIZE = (480, 360)
PLURONIUM_GOLD = "#D4AF37"
PLURONIUM_GOLD_HOVER = "#F3D55B"
PLURONIUM_DARK_BG = "#0A0A0A"
PLURONIUM_PANEL = "#141414"
DISCORD_BANNER_SIZE = (680, 240)
DISCORD_MAX_BYTES = 10 * 1024 * 1024  # 10 MB


def save_gif_under_limit(images, out_path, duration_ms, loop, max_bytes, status_cb=None):
    import io
    def _save(imgs, dur, cols, path):
        processed = []
        for img in imgs:
            if cols < 256:
                processed.append(img.quantize(colors=cols).convert("RGB"))
            else:
                processed.append(img)
        processed[0].save(path, save_all=True, append_images=processed[1:], duration=dur, loop=loop, optimize=True)
        return os.path.getsize(path)
    
    file_size = _save(images, duration_ms, 256, out_path)
    if file_size <= max_bytes:
        return file_size
    
    color_steps = [192, 128, 96, 64, 48, 32, 24, 16, 8]
    skip_steps = [2, 3, 4, 6, 8]
    
    for n_colors in color_steps:
        if status_cb:
            status_cb(f"Compressing… {n_colors} colors")
        file_size = _save(images, duration_ms, n_colors, out_path)
        if file_size <= max_bytes:
            return file_size
    
    for skip in skip_steps:
        reduced = images[::skip]
        if len(reduced) < 2:
            reduced = images[:2]
        adjusted_dur = duration_ms * skip
        for n_colors in [128, 64, 32, 16]:
            if status_cb:
                status_cb(f"Compressing… skip {skip}, {n_colors} colors")
            file_size = _save(reduced, adjusted_dur, n_colors, out_path)
            if file_size <= max_bytes:
                return file_size
    
    return file_size


class GifCreatorApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Pluronium GIF Creator")
        self.geometry("960x720")
        self.minsize(860, 640)
        self.configure(fg_color=PLURONIUM_DARK_BG)

        base_path = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        ico_path = os.path.join(base_path, 'head_transparent.ico')
        png_path = os.path.join(base_path, 'head_transparent.png')
        try:
            if os.path.exists(ico_path):
                self.iconbitmap(ico_path)
            elif os.path.exists(png_path):
                self._icon_img = tk.PhotoImage(file=png_path)
                self.iconphoto(False, self._icon_img)
        except Exception as e:
            print(f"Icon setting failed: {e}")

        self.tabview = ctk.CTkTabview(self, anchor="nw",
                                      segmented_button_fg_color=PLURONIUM_PANEL,
                                      segmented_button_selected_color=PLURONIUM_GOLD,
                                      segmented_button_selected_hover_color=PLURONIUM_GOLD_HOVER,
                                      segmented_button_unselected_hover_color="#333333",
                                      text_color="white")
        self.tabview.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_video = self.tabview.add("Video → GIF")
        self.tab_images = self.tabview.add("Images → GIF")

        VideoToGifTab(self.tab_video)
        ImagesToGifTab(self.tab_images)


class VideoToGifTab:
    def __init__(self, parent):
        self.parent = parent
        self.video_path = None
        self.cap = None
        self.total_frames = 0
        self.video_fps = 30
        self.video_duration = 0
        self.video_width = 0
        self.video_height = 0
        self.preview_after_id = None
        self.is_playing = False
        self.current_preview_frame = 0
        self._build_ui()

    def _build_ui(self):
        file_frame = ctk.CTkFrame(self.parent)
        file_frame.pack(fill="x", padx=10, pady=(10, 5))

        ctk.CTkLabel(file_frame, text="Video File:").pack(side="left", padx=(10, 5))
        self.file_label = ctk.CTkLabel(file_frame, text="No file selected", anchor="w", width=400, fg_color=PLURONIUM_PANEL, corner_radius=6)
        self.file_label.pack(side="left", fill="x", expand=True, padx=5, pady=8)
        ctk.CTkButton(file_frame, text="Browse…", width=100, command=self._browse_video, fg_color=PLURONIUM_GOLD, text_color="black", hover_color=PLURONIUM_GOLD_HOVER).pack(side="right", padx=10)

        mid_frame = ctk.CTkFrame(self.parent, fg_color="transparent")
        mid_frame.pack(fill="both", expand=True, padx=10, pady=5)

        preview_frame = ctk.CTkFrame(mid_frame)
        preview_frame.pack(side="left", fill="both", expand=True, padx=(0, 5))

        self.preview_label = ctk.CTkLabel(preview_frame, text="Preview will appear here", width=PREVIEW_SIZE[0], height=PREVIEW_SIZE[1])
        self.preview_label.pack(padx=10, pady=10, expand=True)

        playback_frame = ctk.CTkFrame(preview_frame, fg_color="transparent")
        playback_frame.pack(fill="x", padx=10, pady=(0, 5))

        self.btn_play = ctk.CTkButton(playback_frame, text="▶ Play", width=80, command=self._toggle_play, fg_color=PLURONIUM_GOLD, text_color="black", hover_color=PLURONIUM_GOLD_HOVER)
        self.btn_play.pack(side="left", padx=5)

        self.frame_slider = ctk.CTkSlider(playback_frame, from_=0, to=100, command=self._on_frame_slider, button_color=PLURONIUM_GOLD, button_hover_color=PLURONIUM_GOLD_HOVER, progress_color=PLURONIUM_GOLD)
        self.frame_slider.pack(side="left", fill="x", expand=True, padx=5)
        self.frame_slider.set(0)

        self.frame_pos_label = ctk.CTkLabel(playback_frame, text="0:00 / 0:00", width=100)
        self.frame_pos_label.pack(side="right", padx=5)

        controls_scroll = ctk.CTkScrollableFrame(mid_frame, width=280, label_text="Settings")
        controls_scroll.pack(side="right", fill="y", padx=(5, 0))

        ctk.CTkLabel(controls_scroll, text="── Presets ──", font=ctk.CTkFont(weight="bold")).pack(pady=(5, 2))
        self.preset_var = ctk.StringVar(value="Custom")
        presets = ["Custom", "Discord Banner (10MB)", "Chat Emote (256KB)", "Social Avatar (2MB)"]
        self.preset_dropdown = ctk.CTkOptionMenu(controls_scroll, values=presets, variable=self.preset_var, command=self._on_preset_change,
                                                 fg_color=PLURONIUM_GOLD, button_color=PLURONIUM_GOLD, button_hover_color=PLURONIUM_GOLD_HOVER, text_color="black", dropdown_fg_color=PLURONIUM_PANEL, dropdown_hover_color="#333333", dropdown_text_color="white")
        self.preset_dropdown.pack(padx=10, pady=4)
        self.preset_info = ctk.CTkLabel(controls_scroll, text="", font=ctk.CTkFont(size=11), text_color="gray")
        self.preset_info.pack(padx=10, pady=(0, 5))

        ctk.CTkLabel(controls_scroll, text="── Trim ──", font=ctk.CTkFont(weight="bold")).pack(pady=(5, 2))
        ctk.CTkLabel(controls_scroll, text="Start Time (s):").pack(anchor="w", padx=10)
        self.start_time_var = ctk.StringVar(value="0.0")
        ctk.CTkEntry(controls_scroll, textvariable=self.start_time_var, width=120).pack(padx=10, pady=2)
        self.btn_set_start = ctk.CTkButton(controls_scroll, text="Set to current position", width=180, height=26, command=self._set_start_to_current, fg_color="gray30", hover_color="gray40")
        self.btn_set_start.pack(padx=10, pady=2)
        ctk.CTkLabel(controls_scroll, text="End Time (s):").pack(anchor="w", padx=10)
        self.end_time_var = ctk.StringVar(value="0.0")
        ctk.CTkEntry(controls_scroll, textvariable=self.end_time_var, width=120).pack(padx=10, pady=2)
        self.btn_set_end = ctk.CTkButton(controls_scroll, text="Set to current position", width=180, height=26, command=self._set_end_to_current, fg_color="gray30", hover_color="gray40")
        self.btn_set_end.pack(padx=10, pady=2)

        ctk.CTkLabel(controls_scroll, text="── Speed ──", font=ctk.CTkFont(weight="bold")).pack(pady=(10, 2))
        ctk.CTkLabel(controls_scroll, text="Playback Speed:").pack(anchor="w", padx=10)
        self.speed_var = ctk.DoubleVar(value=1.0)
        self.speed_slider = ctk.CTkSlider(controls_scroll, from_=0.1, to=4.0, variable=self.speed_var, command=self._update_speed_label, width=200, button_color=PLURONIUM_GOLD, button_hover_color=PLURONIUM_GOLD_HOVER, progress_color=PLURONIUM_GOLD)
        self.speed_slider.pack(padx=10, pady=2)
        self.speed_label = ctk.CTkLabel(controls_scroll, text="1.0×")
        self.speed_label.pack(padx=10)

        ctk.CTkLabel(controls_scroll, text="── Frame Rate ──", font=ctk.CTkFont(weight="bold")).pack(pady=(10, 2))
        ctk.CTkLabel(controls_scroll, text="Output FPS:").pack(anchor="w", padx=10)
        self.fps_var = ctk.IntVar(value=15)
        self.fps_slider = ctk.CTkSlider(controls_scroll, from_=1, to=50, variable=self.fps_var, command=self._update_fps_label, width=200, button_color=PLURONIUM_GOLD, button_hover_color=PLURONIUM_GOLD_HOVER, progress_color=PLURONIUM_GOLD)
        self.fps_slider.pack(padx=10, pady=2)
        self.fps_label = ctk.CTkLabel(controls_scroll, text="15 FPS")
        self.fps_label.pack(padx=10)

        ctk.CTkLabel(controls_scroll, text="── Resize ──", font=ctk.CTkFont(weight="bold")).pack(pady=(10, 2))
        ctk.CTkLabel(controls_scroll, text="Width:").pack(anchor="w", padx=10)
        self.width_var = ctk.StringVar(value="")
        ctk.CTkEntry(controls_scroll, textvariable=self.width_var, width=120, placeholder_text="auto").pack(padx=10, pady=2)
        ctk.CTkLabel(controls_scroll, text="Height:").pack(anchor="w", padx=10)
        self.height_var = ctk.StringVar(value="")
        ctk.CTkEntry(controls_scroll, textvariable=self.height_var, width=120, placeholder_text="auto").pack(padx=10, pady=2)
        self.keep_aspect_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(controls_scroll, text="Keep aspect ratio", variable=self.keep_aspect_var).pack(padx=10, pady=4)

        ctk.CTkLabel(controls_scroll, text="── Quality ──", font=ctk.CTkFont(weight="bold")).pack(pady=(10, 2))
        ctk.CTkLabel(controls_scroll, text="Max Colors (2-256):").pack(anchor="w", padx=10)
        self.colors_var = ctk.IntVar(value=256)
        self.colors_slider = ctk.CTkSlider(controls_scroll, from_=2, to=256, variable=self.colors_var, command=self._update_colors_label, width=200, button_color=PLURONIUM_GOLD, button_hover_color=PLURONIUM_GOLD_HOVER, progress_color=PLURONIUM_GOLD)
        self.colors_slider.pack(padx=10, pady=2)
        self.colors_label = ctk.CTkLabel(controls_scroll, text="256 colors")
        self.colors_label.pack(padx=10)

        ctk.CTkLabel(controls_scroll, text="── Loop ──", font=ctk.CTkFont(weight="bold")).pack(pady=(10, 2))
        self.loop_var = ctk.IntVar(value=0)
        ctk.CTkLabel(controls_scroll, text="Loop count (0 = infinite):").pack(anchor="w", padx=10)
        ctk.CTkEntry(controls_scroll, textvariable=self.loop_var, width=120).pack(padx=10, pady=2)

        self.reverse_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(controls_scroll, text="Reverse playback", variable=self.reverse_var).pack(padx=10, pady=(10, 4))
        self.bounce_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(controls_scroll, text="Bounce (ping-pong)", variable=self.bounce_var).pack(padx=10, pady=4)

        bottom_frame = ctk.CTkFrame(self.parent)
        bottom_frame.pack(fill="x", padx=10, pady=(5, 10))

        self.progress = ctk.CTkProgressBar(bottom_frame, width=400, progress_color=PLURONIUM_GOLD)
        self.progress.pack(side="left", padx=10, pady=10, fill="x", expand=True)
        self.progress.set(0)

        self.status_label = ctk.CTkLabel(bottom_frame, text="Ready", width=120)
        self.status_label.pack(side="left", padx=5)

        ctk.CTkButton(bottom_frame, text="🎬 Create GIF", width=140, height=36, fg_color=PLURONIUM_GOLD, hover_color=PLURONIUM_GOLD_HOVER, text_color="black", command=self._export_gif).pack(side="right", padx=10, pady=10)

    def _browse_video(self):
        path = filedialog.askopenfilename(title="Select Video", filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv *.webm *.wmv *.flv *.m4v"), ("All files", "*.*")])
        if not path:
            return
        self.video_path = path
        self.file_label.configure(text=os.path.basename(path))
        self._load_video(path)

    def _load_video(self, path):
        if self.cap:
            self.cap.release()
        self.cap = cv2.VideoCapture(path)
        self.video_fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
        self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.video_width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.video_height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.video_duration = self.total_frames / self.video_fps

        self.end_time_var.set(f"{self.video_duration:.2f}")
        self.frame_slider.configure(to=max(self.total_frames - 1, 1))
        self.frame_slider.set(0)
        self.current_preview_frame = 0
        self._show_frame(0)
        self._update_time_label()

    def _show_frame(self, frame_no):
        if not self.cap:
            return
        frame_no = int(frame_no)
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
        ret, frame = self.cap.read()
        if not ret:
            return
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame)
        img.thumbnail(PREVIEW_SIZE, Image.Resampling.LANCZOS)
        self._photo = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
        self.preview_label.configure(image=self._photo, text="")

    def _on_frame_slider(self, val):
        self.current_preview_frame = int(float(val))
        self._show_frame(self.current_preview_frame)
        self._update_time_label()

    def _update_time_label(self):
        if self.video_fps <= 0:
            return
        current_s = self.current_preview_frame / self.video_fps
        total_s = self.video_duration
        self.frame_pos_label.configure(text=f"{self._fmt_time(current_s)} / {self._fmt_time(total_s)}")

    @staticmethod
    def _fmt_time(seconds):
        m, s = divmod(int(seconds), 60)
        return f"{m}:{s:02d}"

    def _toggle_play(self):
        if self.is_playing:
            self.is_playing = False
            self.btn_play.configure(text="▶ Play")
        else:
            self.is_playing = True
            self.btn_play.configure(text="⏸ Pause")
            self._play_loop()

    def _play_loop(self):
        if not self.is_playing or not self.cap:
            return
        self.current_preview_frame += 1
        if self.current_preview_frame >= self.total_frames:
            self.current_preview_frame = 0
        self._show_frame(self.current_preview_frame)
        self.frame_slider.set(self.current_preview_frame)
        self._update_time_label()
        delay = int(1000 / self.video_fps)
        self.preview_after_id = self.parent.after(delay, self._play_loop)

    def _set_start_to_current(self):
        if self.video_fps > 0:
            t = self.current_preview_frame / self.video_fps
            self.start_time_var.set(f"{t:.2f}")

    def _set_end_to_current(self):
        if self.video_fps > 0:
            t = self.current_preview_frame / self.video_fps
            self.end_time_var.set(f"{t:.2f}")

    def _update_speed_label(self, val):
        self.speed_label.configure(text=f"{float(val):.1f}×")

    def _update_fps_label(self, val):
        self.fps_label.configure(text=f"{int(float(val))} FPS")

    def _update_colors_label(self, val):
        self.colors_label.configure(text=f"{int(float(val))} colors")

    def _on_preset_change(self, val):
        if val == "Discord Banner (10MB)":
            self.width_var.set("680")
            self.height_var.set("240")
            self.keep_aspect_var.set(False)
            self.preset_info.configure(text="680x240 px · ≤ 10 MB", text_color="#5865F2")
        elif val == "Chat Emote (256KB)":
            self.width_var.set("128")
            self.height_var.set("128")
            self.keep_aspect_var.set(True)
            self.preset_info.configure(text="Max 128x128 px · ≤ 256 KB", text_color="#E91E63")
        elif val == "Social Avatar (2MB)":
            self.width_var.set("400")
            self.height_var.set("400")
            self.keep_aspect_var.set(True)
            self.preset_info.configure(text="Max 400x400 px · ≤ 2 MB", text_color="#1DA1F2")
        else:
            self.width_var.set("")
            self.height_var.set("")
            self.keep_aspect_var.set(True)
            self.preset_info.configure(text="")

    def _export_gif(self):
        if not self.video_path or not self.cap:
            messagebox.showwarning("No Video", "Please load a video file first.")
            return

        out_path = filedialog.asksaveasfilename(title="Save GIF As", defaultextension=".gif", filetypes=[("GIF files", "*.gif")])
        if not out_path:
            return

        self.is_playing = False
        self.btn_play.configure(text="▶ Play")
        self.status_label.configure(text="Exporting…")
        self.progress.set(0)
        threading.Thread(target=self._export_worker, args=(out_path,), daemon=True).start()

    def _export_worker(self, out_path):
        try:
            start_t = float(self.start_time_var.get())
            end_t = float(self.end_time_var.get())
            speed = self.speed_var.get()
            out_fps = int(self.fps_var.get())
            n_colors = int(self.colors_var.get())
            loop = int(self.loop_var.get())
            reverse = self.reverse_var.get()
            bounce = self.bounce_var.get()
            target_w = self.width_var.get().strip()
            target_h = self.height_var.get().strip()
            keep_aspect = self.keep_aspect_var.get()
            target_w = int(target_w) if target_w else None
            target_h = int(target_h) if target_h else None

            cap = cv2.VideoCapture(str(self.video_path))
            fps = cap.get(cv2.CAP_PROP_FPS) or 30
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

            start_frame = int(start_t * fps)
            end_frame = int(end_t * fps)
            start_frame = max(0, min(start_frame, total - 1))
            end_frame = max(start_frame + 1, min(end_frame, total))
            frame_step = max(1, int(round(fps / out_fps * speed)))
            frames_to_read = list(range(start_frame, end_frame, frame_step))
            n_total = len(frames_to_read)

            if target_w and target_h:
                out_size = (target_w, target_h)
            elif target_w:
                ratio = target_w / w
                out_size = (target_w, int(h * ratio))
            elif target_h:
                ratio = target_h / h
                out_size = (int(w * ratio), target_h)
            else:
                out_size = None

            images = []
            for idx, fno in enumerate(frames_to_read):
                cap.set(cv2.CAP_PROP_POS_FRAMES, fno)
                ret, frame = cap.read()
                if not ret:
                    continue
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                img = Image.fromarray(frame)
                if out_size:
                    if keep_aspect:
                        img.thumbnail(out_size, Image.Resampling.LANCZOS)
                    else:
                        img = img.resize(out_size, Image.Resampling.LANCZOS)
                if n_colors < 256:
                    img = img.quantize(colors=n_colors).convert("RGB")
                images.append(img)
                progress = (idx + 1) / n_total
                self.parent.after(0, self.progress.set, progress)

            cap.release()

            if not images:
                self.parent.after(0, lambda: messagebox.showerror("Error", "No frames extracted."))
                self.parent.after(0, lambda: self.status_label.configure(text="Ready"))
                return

            if reverse:
                images = images[::-1]
            if bounce:
                images = images + images[-2:0:-1]

            duration_ms = int(1000 / out_fps)
            preset = self.preset_var.get()

            if preset != "Custom":
                limit_map = {"Discord Banner (10MB)": 10 * 1024 * 1024, "Chat Emote (256KB)": 256 * 1024, "Social Avatar (2MB)": 2 * 1024 * 1024}
                max_bytes = limit_map.get(preset, 10 * 1024 * 1024)

                def _status(msg):
                    self.parent.after(0, lambda m=msg: self.status_label.configure(text=m))
                file_size_bytes = save_gif_under_limit(images, out_path, duration_ms, loop, max_bytes, status_cb=_status)
                file_size = file_size_bytes / 1024
                over = file_size_bytes > max_bytes
                size_str = f"{file_size:.0f} KB"
                limit_kb = max_bytes / 1024
                limit_str = f"{limit_kb/1024:.0f} MB" if limit_kb >= 1024 else f"{limit_kb:.0f} KB"
                
                if over:
                    msg = f"GIF saved but still {size_str} (exceeds {limit_str} limit).\n{out_path}"
                    self.parent.after(0, lambda: messagebox.showwarning("Size Warning", msg))
                else:
                    self.parent.after(0, lambda: messagebox.showinfo("Success ✅", f"{preset} GIF saved!\n{out_path}\nSize: {size_str} (under {limit_str} ✓)"))
            else:
                images[0].save(out_path, save_all=True, append_images=images[1:], duration=duration_ms, loop=loop, optimize=True)
                file_size = os.path.getsize(out_path) / 1024
                self.parent.after(0, lambda: messagebox.showinfo("Success", f"GIF saved to:\n{out_path}\nSize: {file_size:.1f} KB"))

            self.parent.after(0, lambda: self.status_label.configure(text=f"Done! ({file_size:.0f} KB)"))
            self.parent.after(0, self.progress.set, 1.0)

        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Export Error", str(e)))
            self.parent.after(0, lambda: self.status_label.configure(text="Error"))


class ImagesToGifTab:
    def __init__(self, parent):
        self.parent = parent
        self.image_paths = []
        self.thumbnails = {}
        self.selected_index = None
        self._build_ui()

    def _build_ui(self):
        top_frame = ctk.CTkFrame(self.parent)
        top_frame.pack(fill="x", padx=10, pady=(10, 5))
        ctk.CTkButton(top_frame, text="➕ Add Images", width=130, command=self._add_images).pack(side="left", padx=5)
        ctk.CTkButton(top_frame, text="🗑 Remove Selected", width=140, command=self._remove_selected).pack(side="left", padx=5)
        ctk.CTkButton(top_frame, text="🧹 Clear All", width=100, command=self._clear_all).pack(side="left", padx=5)
        ctk.CTkButton(top_frame, text="⬆ Move Up", width=100, command=self._move_up).pack(side="right", padx=5)
        ctk.CTkButton(top_frame, text="⬇ Move Down", width=100, command=self._move_down).pack(side="right", padx=5)

        mid_frame = ctk.CTkFrame(self.parent, fg_color="transparent")
        mid_frame.pack(fill="both", expand=True, padx=10, pady=5)

        list_frame = ctk.CTkFrame(mid_frame)
        list_frame.pack(side="left", fill="both", expand=True, padx=(0, 5))
        ctk.CTkLabel(list_frame, text="Image Sequence:", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10, pady=(5, 2))

        list_inner = ctk.CTkFrame(list_frame, fg_color="transparent")
        list_inner.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.listbox = tk.Listbox(list_inner, selectmode=tk.SINGLE, bg="#2b2b2b", fg="white", font=("Segoe UI", 11), selectbackground="#1f6aa5", selectforeground="white", relief="flat", borderwidth=0, highlightthickness=0)
        scrollbar = ctk.CTkScrollbar(list_inner, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self._on_select)
        self.count_label = ctk.CTkLabel(list_frame, text="0 frames")
        self.count_label.pack(padx=10, pady=(0, 5))

        right_frame = ctk.CTkFrame(mid_frame)
        right_frame.pack(side="right", fill="y", padx=(5, 0))
        ctk.CTkLabel(right_frame, text="Preview:", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10, pady=(5, 2))
        self.preview_label = ctk.CTkLabel(right_frame, text="Select an image", width=280, height=210)
        self.preview_label.pack(padx=10, pady=5)
        self.btn_preview_gif = ctk.CTkButton(right_frame, text="▶ Preview GIF", width=160, command=self._preview_gif)
        self.btn_preview_gif.pack(pady=5)

        settings_frame = ctk.CTkFrame(right_frame)
        settings_frame.pack(fill="x", padx=10, pady=(10, 5))
        ctk.CTkLabel(settings_frame, text="── Presets ──", font=ctk.CTkFont(weight="bold")).pack(pady=(5, 2))
        self.preset_var = ctk.StringVar(value="Custom")
        presets = ["Custom", "Discord Banner (10MB)", "Chat Emote (256KB)", "Social Avatar (2MB)"]
        self.preset_dropdown = ctk.CTkOptionMenu(settings_frame, values=presets, variable=self.preset_var, command=self._on_preset_change)
        self.preset_dropdown.pack(padx=10, pady=4)
        self.preset_info = ctk.CTkLabel(settings_frame, text="", font=ctk.CTkFont(size=11), text_color="gray")
        self.preset_info.pack(padx=10, pady=(0, 5))

        ctk.CTkLabel(settings_frame, text="── Settings ──", font=ctk.CTkFont(weight="bold")).pack(pady=(5, 2))
        ctk.CTkLabel(settings_frame, text="Frame Duration (ms):").pack(anchor="w", padx=10)
        self.duration_var = ctk.IntVar(value=100)
        self.duration_slider = ctk.CTkSlider(settings_frame, from_=20, to=2000, variable=self.duration_var, command=self._update_duration_label, width=200)
        self.duration_slider.pack(padx=10, pady=2)
        self.duration_label = ctk.CTkLabel(settings_frame, text="100 ms (10 FPS)")
        self.duration_label.pack(padx=10)

        ctk.CTkLabel(settings_frame, text="Resize Width:").pack(anchor="w", padx=10, pady=(8, 0))
        self.img_width_var = ctk.StringVar(value="")
        ctk.CTkEntry(settings_frame, textvariable=self.img_width_var, width=120, placeholder_text="auto").pack(padx=10, pady=2)
        ctk.CTkLabel(settings_frame, text="Resize Height:").pack(anchor="w", padx=10)
        self.img_height_var = ctk.StringVar(value="")
        ctk.CTkEntry(settings_frame, textvariable=self.img_height_var, width=120, placeholder_text="auto").pack(padx=10, pady=2)
        self.img_keep_aspect_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(settings_frame, text="Keep aspect ratio", variable=self.img_keep_aspect_var).pack(padx=10, pady=4)

        ctk.CTkLabel(settings_frame, text="Loop count (0 = infinite):").pack(anchor="w", padx=10)
        self.img_loop_var = ctk.IntVar(value=0)
        ctk.CTkEntry(settings_frame, textvariable=self.img_loop_var, width=120).pack(padx=10, pady=2)
        self.img_reverse_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(settings_frame, text="Reverse order", variable=self.img_reverse_var).pack(padx=10, pady=4)
        self.img_bounce_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(settings_frame, text="Bounce (ping-pong)", variable=self.img_bounce_var).pack(padx=10, pady=4)

        bottom_frame = ctk.CTkFrame(self.parent)
        bottom_frame.pack(fill="x", padx=10, pady=(5, 10))
        self.progress = ctk.CTkProgressBar(bottom_frame, width=400)
        self.progress.pack(side="left", padx=10, pady=10, fill="x", expand=True)
        self.progress.set(0)
        self.status_label = ctk.CTkLabel(bottom_frame, text="Ready", width=120)
        self.status_label.pack(side="left", padx=5)
        ctk.CTkButton(bottom_frame, text="🎬 Create GIF", width=140, height=36, fg_color="#28a745", hover_color="#218838", command=self._export_gif).pack(side="right", padx=10, pady=10)

    def _add_images(self):
        paths = filedialog.askopenfilenames(title="Select Images", filetypes=[("Image files", "*.png *.jpg *.jpeg *.bmp *.webp *.tiff"), ("All files", "*.*")])
        if not paths:
            return
        for p in paths:
            self.image_paths.append(p)
            self.listbox.insert(tk.END, os.path.basename(p))
        self._update_count()

    def _remove_selected(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        self.image_paths.pop(idx)
        self.listbox.delete(idx)
        self._update_count()
        self.preview_label.configure(image=None, text="Select an image")

    def _clear_all(self):
        self.image_paths.clear()
        self.listbox.delete(0, tk.END)
        self._update_count()
        self.preview_label.configure(image=None, text="Select an image")

    def _move_up(self):
        sel = self.listbox.curselection()
        if not sel or int(sel[0]) == 0:
            return
        idx = int(sel[0])
        self.image_paths[idx], self.image_paths[idx - 1] = self.image_paths[idx - 1], self.image_paths[idx]
        name = self.listbox.get(idx)
        self.listbox.delete(idx)
        self.listbox.insert(idx - 1, name)
        self.listbox.selection_set(idx - 1)

    def _move_down(self):
        sel = self.listbox.curselection()
        if not sel or int(sel[0]) >= len(self.image_paths) - 1:
            return
        idx = int(sel[0])
        self.image_paths[idx], self.image_paths[idx + 1] = self.image_paths[idx + 1], self.image_paths[idx]
        name = self.listbox.get(idx)
        self.listbox.delete(idx)
        self.listbox.insert(idx + 1, name)
        self.listbox.selection_set(idx + 1)

    def _on_select(self, event):
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        path = self.image_paths[idx]
        try:
            img = Image.open(path)
            img.thumbnail((280, 210), Image.Resampling.LANCZOS)
            self._photo = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self.preview_label.configure(image=self._photo, text="")
        except Exception as e:
            self.preview_label.configure(text=f"Error: {e}")

    def _update_count(self):
        n = len(self.image_paths)
        self.count_label.configure(text=f"{n} frame{'s' if n != 1 else ''}")

    def _update_duration_label(self, val):
        ms = int(float(val))
        fps = 1000 / ms if ms > 0 else 0
        self.duration_label.configure(text=f"{ms} ms ({fps:.1f} FPS)")

    def _on_preset_change(self, val):
        if val == "Discord Banner (10MB)":
            self.img_width_var.set("680")
            self.img_height_var.set("240")
            self.img_keep_aspect_var.set(False)
            self.preset_info.configure(text="680x240 px · ≤ 10 MB", text_color="#5865F2")
        elif val == "Chat Emote (256KB)":
            self.img_width_var.set("128")
            self.img_height_var.set("128")
            self.img_keep_aspect_var.set(True)
            self.preset_info.configure(text="Max 128x128 px · ≤ 256 KB", text_color="#E91E63")
        elif val == "Social Avatar (2MB)":
            self.img_width_var.set("400")
            self.img_height_var.set("400")
            self.img_keep_aspect_var.set(True)
            self.preset_info.configure(text="Max 400x400 px · ≤ 2 MB", text_color="#1DA1F2")
        else:
            self.img_width_var.set("")
            self.img_height_var.set("")
            self.img_keep_aspect_var.set(True)
            self.preset_info.configure(text="")

    def _preview_gif(self):
        if len(self.image_paths) < 2:
            messagebox.showwarning("Not Enough Images", "Please add at least 2 images.")
            return
        threading.Thread(target=self._preview_worker, daemon=True).start()

    def _preview_worker(self):
        try:
            images = self._load_and_process_images()
            if not images:
                return
            duration_ms = self.duration_var.get()
            tmp = tempfile.NamedTemporaryFile(suffix=".gif", delete=False)
            tmp_path = tmp.name
            tmp.close()
            images[0].save(tmp_path, save_all=True, append_images=images[1:], duration=duration_ms, loop=0, optimize=True)
            self.parent.after(0, self._show_gif_preview, tmp_path)
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Preview Error", str(e)))

    def _show_gif_preview(self, gif_path):
        win = ctk.CTkToplevel(self.parent)
        win.title("GIF Preview")
        win.geometry("520x440")
        win.attributes("-topmost", True)
        label = ctk.CTkLabel(win, text="")
        label.pack(expand=True, padx=10, pady=10)
        gif = Image.open(gif_path)
        frames = []
        durations = []
        try:
            for frame in ImageSequence.Iterator(gif):
                f = frame.copy().convert("RGBA")
                f.thumbnail((500, 400), Image.Resampling.LANCZOS)
                frames.append(ctk.CTkImage(light_image=f, dark_image=f, size=f.size))
                durations.append(frame.info.get("duration", 100))
        except EOFError:
            pass
        if not frames:
            label.configure(text="No frames to show")
            return
        def animate(idx=0):
            if not win.winfo_exists():
                return
            label.configure(image=frames[idx])
            next_idx = (idx + 1) % len(frames)
            delay = durations[idx] if idx < len(durations) else 100
            win.after(delay, animate, next_idx)
        animate()
        def on_close():
            try:
                os.unlink(gif_path)
            except OSError:
                pass
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", on_close)

    def _load_and_process_images(self):
        target_w = self.img_width_var.get().strip()
        target_h = self.img_height_var.get().strip()
        keep_aspect = self.img_keep_aspect_var.get()
        reverse = self.img_reverse_var.get()
        bounce = self.img_bounce_var.get()
        target_w = int(target_w) if target_w else None
        target_h = int(target_h) if target_h else None
        paths = list(self.image_paths)
        images = []
        for i, p in enumerate(paths):
            img = Image.open(p).convert("RGB")
            if target_w or target_h:
                w, h = img.size
                if target_w and target_h:
                    out_size = (target_w, target_h)
                elif target_w:
                    ratio = target_w / w
                    out_size = (target_w, int(h * ratio))
                elif target_h:
                    ratio = target_h / h
                    out_size = (int(w * ratio), target_h)
                else:
                    out_size = (w, h)
                if keep_aspect:
                    img.thumbnail(out_size, Image.Resampling.LANCZOS)
                else:
                    img = img.resize(out_size, Image.Resampling.LANCZOS)
            images.append(img)
        if not images:
            return []
        max_w = max(im.size[0] for im in images)
        max_h = max(im.size[1] for im in images)
        padded = []
        for img in images:
            canvas = Image.new("RGB", (max_w, max_h), (0, 0, 0))
            x = (max_w - img.size[0]) // 2
            y = (max_h - img.size[1]) // 2
            canvas.paste(img, (x, y))
            padded.append(canvas)
        if reverse:
            padded = padded[::-1]
        if bounce:
            padded = padded + padded[-2:0:-1]
        return padded

    def _export_gif(self):
        if len(self.image_paths) < 2:
            messagebox.showwarning("Not Enough Images", "Please add at least 2 images.")
            return
        out_path = filedialog.asksaveasfilename(title="Save GIF As", defaultextension=".gif", filetypes=[("GIF files", "*.gif")])
        if not out_path:
            return
        self.status_label.configure(text="Exporting…")
        self.progress.set(0)
        threading.Thread(target=self._export_worker, args=(out_path,), daemon=True).start()

    def _export_worker(self, out_path):
        try:
            images = self._load_and_process_images()
            if not images:
                self.parent.after(0, lambda: messagebox.showerror("Error", "No images to export."))
                self.parent.after(0, lambda: self.status_label.configure(text="Ready"))
                return
            self.parent.after(0, self.progress.set, 0.5)
            duration_ms = self.duration_var.get()
            loop = self.img_loop_var.get()
            preset = self.preset_var.get()
            if preset != "Custom":
                limit_map = {"Discord Banner (10MB)": 10 * 1024 * 1024, "Chat Emote (256KB)": 256 * 1024, "Social Avatar (2MB)": 2 * 1024 * 1024}
                max_bytes = limit_map[preset]
                def _status(msg):
                    self.parent.after(0, lambda m=msg: self.status_label.configure(text=m))
                file_size_bytes = save_gif_under_limit(images, out_path, duration_ms, loop, max_bytes, status_cb=_status)
                file_size = file_size_bytes / 1024
                over = file_size_bytes > max_bytes
                size_str = f"{file_size:.0f} KB"
                limit_kb = max_bytes / 1024
                limit_str = f"{limit_kb/1024:.0f} MB" if limit_kb >= 1024 else f"{limit_kb:.0f} KB"
                if over:
                    msg = f"GIF saved but still {size_str} (exceeds {limit_str} limit).\n{out_path}"
                    self.parent.after(0, lambda: messagebox.showwarning("Size Warning", msg))
                else:
                    self.parent.after(0, lambda: messagebox.showinfo("Success ✅", f"{preset} GIF saved!\n{out_path}\nSize: {size_str} (under {limit_str} ✓)"))
            else:
                images[0].save(out_path, save_all=True, append_images=images[1:], duration=duration_ms, loop=loop, optimize=True)
                file_size = os.path.getsize(out_path) / 1024
                self.parent.after(0, lambda: messagebox.showinfo("Success", f"GIF saved to:\n{out_path}\nSize: {file_size:.1f} KB"))
            self.parent.after(0, self.progress.set, 1.0)
            self.parent.after(0, lambda: self.status_label.configure(text=f"Done! ({file_size:.0f} KB)"))
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Export Error", str(e)))
            self.parent.after(0, lambda: self.status_label.configure(text="Error"))


if __name__ == "__main__":
    app = GifCreatorApp()
    app.mainloop()