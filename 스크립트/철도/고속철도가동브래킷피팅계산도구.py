import math
import os
import tkinter as tk
from tkinter import messagebox, filedialog

import ezdxf
import matplotlib.pyplot as plt

import cantilever350

plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False


def to_mm(pt):
    """m 단위 (x, y) 튜플을 mm 단위로 변환"""
    return (pt[0] * 1000.0, pt[1] * 1000.0)


def to_mm_seg(seg):
    """m 단위 선분 ((x1, y1), (x2, y2))을 mm 단위로 변환"""
    return (to_mm(seg[0]), to_mm(seg[1]))


class CantileverGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("350급 고속철도 가동브래킷 피팅 계산 도구 (Core 연동)")
        self.resizable(False, False)

        self.c: cantilever350.Cantilever | None = None
        self.gauge_mm: float = 0.0
        self.mast_height_mm: float = 0.0

        self._build_ui()

    def _build_ui(self):
        frame_input = tk.Frame(self, padx=12, pady=10)
        frame_input.grid(row=0, column=0, sticky="nsew")

        fields = [
            ("건식게이지 (전주면~궤도중심, mm)", "2880", "gauge"),
            ("편위 (전주 쪽 −, mm)", "-230", "stagger"),
            ("가고 (mm)", "1400", "system_height"),
            ("전차선 높이 (mm)", "5080", "cw_height"),
            ("전주 상단 높이 (RL 기준, mm)", "7140", "mast_height"),
            ("하부 고정금구~피팅 높이차 f (mm)", "110", "fitting_rise"),
            ("상부~하부 피팅 간격 h (mm)", "1800", "spacing"),
            ("밴드 간격 (mm)", "1910", "band_spacing"),
            ("전차선~수평파이프 높이 (mm)", "600", "arm_height"),
            ("전주면~피팅 거리 (mm)", "200", "mast_to_fitting"),
            ("들림량 lift (비작용 F형, mm)", "0", "lift"),
        ]

        self.entries = {}
        for idx, (label_text, default_val, key) in enumerate(fields):
            tk.Label(frame_input, text=label_text, anchor="w").grid(
                row=idx, column=0, sticky="w", pady=2
            )
            entry = tk.Entry(frame_input, width=15)
            entry.insert(0, default_val)
            entry.grid(row=idx, column=1, padx=(10, 0), pady=2)
            self.entries[key] = entry

        # 브래킷 타입 (O / I)
        row_idx = len(fields)
        tk.Label(frame_input, text="브래킷 타입", anchor="w").grid(
            row=row_idx, column=0, sticky="w", pady=2
        )
        self.bracket_type_var = tk.StringVar(value="O")
        frame_type = tk.Frame(frame_input)
        frame_type.grid(row=row_idx, column=1, sticky="w", padx=(10, 0))
        tk.Radiobutton(frame_type, text="O형(압축)", variable=self.bracket_type_var, value="O").pack(side="left")
        tk.Radiobutton(frame_type, text="I형(인장)", variable=self.bracket_type_var, value="I").pack(side="left")

        # 터널 인장형 옵션 (I형일 때 수평/보조/사각파이프 생략 여부)
        row_idx += 1
        self.i_arm_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            frame_input,
            text="I형 수평·보조파이프 사용 (해제 시 터널 인장형)",
            variable=self.i_arm_var,
        ).grid(row=row_idx, column=0, columnspan=2, sticky="w", pady=(6, 2))

        # 버튼 영역
        frame_btn = tk.Frame(self, padx=12)
        frame_btn.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        tk.Button(frame_btn, text="계산하기", width=12, command=self.run_calculation).pack(side="left", padx=3)
        tk.Button(frame_btn, text="DXF 저장", width=12, command=self.save_dxf).pack(side="left", padx=3)
        tk.Button(frame_btn, text="시각화", width=12, command=self.show_plot).pack(side="left", padx=3)
        tk.Button(frame_btn, text="종료", width=10, command=self.destroy).pack(side="right", padx=3)

    def _get_float(self, key: str) -> float:
        return float(self.entries[key].get())

    def run_calculation(self):
        try:
            gauge_mm = self._get_float("gauge")
            stagger_mm = self._get_float("stagger")
            system_height_mm = self._get_float("system_height")
            cw_height_mm = self._get_float("cw_height")
            mast_height_mm = self._get_float("mast_height")
            lift_mm = self._get_float("lift")

            settings = {
                "fitting_rise": self._get_float("fitting_rise") * 0.001,
                "spacing": self._get_float("spacing") * 0.001,
                "band_spacing": self._get_float("band_spacing") * 0.001,
                "arm_height": self._get_float("arm_height") * 0.001,
                "mast_to_fitting": self._get_float("mast_to_fitting") * 0.001,
                "i_arm": self.i_arm_var.get(),
            }
        except ValueError:
            messagebox.showerror("입력 오류", "모든 입력값은 숫자로 입력해야 합니다.")
            return

        bracket_type = self.bracket_type_var.get()

        # 코어 계산 (단위: m)
        c = cantilever350.solve(
            gauge=gauge_mm * 0.001,
            stagger=stagger_mm * 0.001,
            cw_height=cw_height_mm * 0.001,
            system_height=system_height_mm * 0.001,
            bracket_type=bracket_type,
            settings=settings,
            lift=lift_mm * 0.001,
        )

        self.c = c
        self.gauge_mm = gauge_mm
        self.mast_height_mm = mast_height_mm

        lengths = c.lengths()
        msg_lines = [
            f"하부 피팅 높이: {c.hinge_lower[1]:.3f} m (m = {c.m * 1000:.0f} mm)",
            f"하부 고정금구(밴드) 높이: {c.band_lower:.3f} m",
            f"상부 피팅 높이: {c.hinge_upper[1]:.3f} m",
            f"경사파이프 각도: {math.degrees(c.theta):.2f}°",
            "-" * 32,
            f"경사파이프 길이: {lengths['slope']:.3f} m",
            f"상부파이프 길이: {lengths['top']:.3f} m",
        ]
        if "arm" in lengths:
            msg_lines.append(f"수평파이프 길이: {lengths['arm']:.3f} m")
        if "rigid" in lengths:
            msg_lines.append(f"보조파이프 길이: {lengths['rigid']:.3f} m")
        if "strut" in lengths:
            msg_lines.append(f"사각파이프 길이: {lengths['strut']:.3f} m")
        if "drop" in lengths:
            msg_lines.append(f"곡선당김금구 수직파이프 길이: {lengths['drop']:.3f} m")

        messagebox.showinfo("계산 결과", "\n".join(msg_lines))

    def _ensure_calculated(self) -> bool:
        if self.c is None:
            messagebox.showwarning("알림", "먼저 '계산하기'를 실행해주세요.")
            return False
        return True

    def save_dxf(self):
        if not self._ensure_calculated():
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".dxf",
            filetypes=[("DXF 파일", "*.dxf")],
            initialfile="structure.dxf",
            title="DXF 저장",
        )
        if not file_path:
            return

        c = self.c
        doc = ezdxf.new(dxfversion="R2010")
        msp = doc.modelspace()

        # 전주 (mm)
        msp.add_line((-self.gauge_mm, 0), (-self.gauge_mm, self.mast_height_mm))

        # 파이프류 (None이 아닌 것만)
        for name in ("slope", "top", "arm", "rigid", "strut", "drop"):
            seg = getattr(c, name)
            if seg is not None:
                p1, p2 = to_mm_seg(seg)
                msp.add_line(p1, p2)

        # 전차선, 조가선, 곡선당김금구 고리
        msp.add_circle(to_mm(c.cw), radius=50)
        msp.add_circle(to_mm(c.mw), radius=50)
        if c.steady is not None:
            msp.add_circle(to_mm(c.steady), radius=30)

        os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
        doc.saveas(file_path)
        messagebox.showinfo("DXF 저장", f"저장 완료:\n{file_path}")

    def show_plot(self):
        if not self._ensure_calculated():
            return

        c = self.c
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.set_aspect("equal")

        # 전주
        ax.plot(
            [-self.gauge_mm, -self.gauge_mm],
            [0, self.mast_height_mm],
            "g-",
            linewidth=3,
            label="전주",
        )

        # 파이프 스타일 정의
        styles = [
            ("slope", "b-", "경사파이프"),
            ("top", "r-", "상부파이프"),
            ("arm", "m-", "수평파이프"),
            ("rigid", "c-", "보조파이프"),
            ("strut", "y-", "사각파이프"),
            ("drop", "k--", "수직파이프(곡선당김)"),
        ]

        for attr, fmt, label in styles:
            seg = getattr(c, attr)
            if seg is not None:
                (x1, y1), (x2, y2) = to_mm_seg(seg)
                ax.plot([x1, x2], [y1, y2], fmt, linewidth=2, label=label)

        # 전차선, 조가선, 곡선당김금구 고리
        cw_x, cw_y = to_mm(c.cw)
        mw_x, mw_y = to_mm(c.mw)
        ax.scatter(cw_x, cw_y, color="red", zorder=5, label="전차선(CW)")
        ax.scatter(mw_x, mw_y, color="blue", zorder=5, label="조가선(MW)")

        if c.steady is not None:
            sx, sy = to_mm(c.steady)
            ax.scatter(sx, sy, color="black", marker="x", zorder=5, label="곡선당김금구 고리")

        ax.set_title("350급 고속철도 가동브래킷 시각화")
        ax.set_xlabel("X (mm)")
        ax.set_ylabel("Y (mm)")
        ax.grid(True, linestyle=":")
        ax.legend(loc="best", fontsize=8)
        plt.tight_layout()
        plt.show()


if __name__ == "__main__":
    app = CantileverGUI()
    app.mainloop()