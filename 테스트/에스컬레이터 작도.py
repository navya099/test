import math
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import platform  # <--- 이 줄이 꼭 필요합니다!

system_name = platform.system()

if system_name == 'Windows':
    plt.rcParams['font.family'] = 'Malgun Gothic'
elif system_name == 'Darwin': # macOS
    plt.rcParams['font.family'] = 'AppleGothic'
elif system_name == 'Linux':
    # Linux에는 보통 나눔고딕이나 본고딕(Noto Sans)이 설치됨
    plt.rcParams['font.family'] = 'NanumGothic'

# 마이너스(-) 기호 깨짐 방지
plt.rcParams['axes.unicode_minus'] = False

import math
import matplotlib.pyplot as plt
import matplotlib.patches as patches


class EscalatorGenerator:
    # 도면(WORLDCLASS ESCALATOR 30°) 기반 제원표
    SECTION_DIMS = {
        800: {'W1': 594, 'W2': 839, 'W3': 1132, 'W4': 1082, 'W5': 1232},
        1000: {'W1': 813, 'W2': 1057, 'W3': 1350, 'W4': 1300, 'W5': 1450},
        1200: {'W1': 1014, 'W2': 1257, 'W3': 1550, 'W4': 1500, 'W5': 1650}
    }

    def __init__(
            self,
            rise: float = 4500,  # 수직 층고 (mm)
            slab_thick: float = 500,  # 상층 슬래브+천장마감 두께 (mm)
            step_width: int = 1000,  # 발판 폭 (800, 1000, 1200)
            angle_deg: float = 30.0,  # 경사각 (30 또는 35)
            layout: str = 'parallel',  # 'single' 또는 'parallel'
            gap_between: float = 400,  # 병렬 배치 시 대수 간 간격 (mm)
            head_room: float = 2300,  # 최소 머리 여유 높이 (mm)
            side_margin: float = 75,  # 편측 시공 여유치 (mm)
            len_margin: float = 100  # 길이 방향 머리 충돌 여유치 (mm)
    ):
        if step_width not in self.SECTION_DIMS:
            raise ValueError("step_width는 800, 1000, 1200 중 하나여야 합니다.")

        self.rise = rise
        self.slab_thick = slab_thick
        self.step_width = step_width
        self.angle_deg = angle_deg
        self.layout = layout
        self.gap_between = gap_between
        self.head_room = head_room
        self.side_margin = side_margin
        self.len_margin = len_margin

        self.dims = self.SECTION_DIMS[step_width]
        self.run_lower = 2200
        self.run_upper = 2500
        self.truss_depth = 950
        self.rebate_depth = 200

        # 초기화 시 전체 좌표 자동 계산
        self.geo = self._calculate_geometry()

    def _calculate_geometry(self) -> dict:
        """평면, 종단면, 횡단면의 모든 핵심 좌표를 계산하여 딕셔너리로 반환"""
        rad = math.radians(self.angle_deg)
        tan_a = math.tan(rad)

        # 1. 종단면(X-Z) 기준 좌표
        wp_upper_x = self.rise / tan_a
        y_head_limit = self.rise - self.slab_thick - self.head_room
        x_open_start = (y_head_limit / tan_a) - self.len_margin
        x_open_end = wp_upper_x + 1500
        open_length = x_open_end - x_open_start

        # 중간 지지대 필요 여부 체크 (도면 Note 1: AA > 16855mm)
        total_aa = wp_upper_x + 2213 + 2070 + 100
        need_mid_support = total_aa > 16855

        # 2. 평면(X-Y) 및 횡단면(Y-Z) 폭 좌표
        w4 = self.dims['W4']
        w5 = self.dims['W5']

        if self.layout == 'single':
            centers_y = [0.0]
            open_width = w4 + (self.side_margin * 2)
        else:  # parallel
            pitch = w4 + self.gap_between
            centers_y = [-pitch / 2, pitch / 2]
            # 간격이 600mm 미만이면 단일 통합 오프닝으로 처리
            open_width = (w4 * 2) + self.gap_between + (self.side_margin * 2)

        rebate_width = open_width + 200  # 양측 100mm씩 날개 거치 턱 추가

        return {
            'wp_upper_x': wp_upper_x,
            'x_open_start': x_open_start,
            'x_open_end': x_open_end,
            'open_length': round(open_length, 1),
            'open_width': round(open_width, 1),
            'rebate_width': round(rebate_width, 1),
            'centers_y': centers_y,
            'total_aa': round(total_aa, 1),
            'need_mid_support': need_mid_support,
            'head_check_x': x_open_start + self.len_margin
        }

    def get_summary(self) -> dict:
        """CAD 내보내기나 구조 해석 모듈로 넘길 핵심 제원 요약 반환"""
        return {
            'Floor_Opening_Size_mm': f"{self.geo['open_length']} x {self.geo['open_width']}",
            'Rebate_Pocket_Width_mm': self.geo['rebate_width'],
            'Total_Horizontal_AA_mm': self.geo['total_aa'],
            'Intermediate_Support_Required': self.geo['need_mid_support'],
            'Coordinates': self.geo
        }

    def plot_all_views(self):
        """평면도, 종단면도, 횡단면도를 하나의 창에 동시 출력"""
        fig = plt.figure(figsize=(15, 10))
        gs = fig.add_gridspec(2, 2, height_ratios=[1, 1.1])

        ax_plan = fig.add_subplot(gs[0, 0])  # 좌상단: 평면도
        ax_elev = fig.add_subplot(gs[0, 1])  # 우상단: 종단면도
        ax_sect = fig.add_subplot(gs[1, :])  # 하단 전체: 횡단면도

        self._draw_plan(ax_plan)
        self._draw_elevation(ax_elev)
        self._draw_cross_section(ax_sect)

        plt.suptitle(
            f"Auto-Generated Escalator Drawings | Rise: {self.rise}mm, W{self.step_width}, {self.layout.upper()} "
            f"(Opening: {int(self.geo['open_length'])} x {int(self.geo['open_width'])}mm)",
            fontsize=14, fontweight='bold'
        )
        plt.tight_layout()
        plt.show()

    def _draw_plan(self, ax):
        g = self.geo
        w4, w5 = self.dims['W4'], self.dims['W5']
        open_w = g['open_width']

        # 오프닝 박스 및 X 표시
        ax.add_patch(patches.Rectangle(
            (g['x_open_start'], -open_w / 2), g['open_length'], open_w,
            facecolor='#fff5f5', edgecolor='red', lw=2, linestyle='--'
        ))
        ax.plot([g['x_open_start'], g['x_open_end']], [-open_w / 2, open_w / 2], 'r--', lw=0.8)
        ax.plot([g['x_open_start'], g['x_open_end']], [open_w / 2, -open_w / 2], 'r--', lw=0.8)

        # 에스컬레이터 본체 및 상부 날개
        total_len = g['wp_upper_x'] + self.run_upper + self.run_lower
        for cy in g['centers_y']:
            ax.add_patch(patches.Rectangle(
                (-self.run_lower, cy - w4 / 2), total_len, w4,
                facecolor='#d9edf7', edgecolor='#005580', lw=1.5, alpha=0.85
            ))
            ax.add_patch(patches.Rectangle(
                (g['x_open_end'], cy - w5 / 2), 250, w5,
                facecolor='orange', edgecolor='black'
            ))

        ax.set_aspect('equal')
        ax.set_xlim(-self.run_lower - 500, g['wp_upper_x'] + self.run_upper + 1000)
        ax.set_ylim(-open_w - 800, open_w + 800)
        ax.set_title("1. Floor Plan & Slab Opening", fontweight='bold')
        ax.grid(True, linestyle=':', alpha=0.5)

    def _draw_elevation(self, ax):
        g = self.geo
        wp_x = g['wp_upper_x']
        tan_a = math.tan(math.radians(self.angle_deg))

        # 바닥 및 하부 피트
        ax.plot([-self.run_lower - 500, wp_x + self.run_upper + 500], [0, 0], 'k-', lw=1.5)
        ax.add_patch(patches.Rectangle((-self.run_lower, -1100), self.run_lower + 500, 1100, facecolor='#e0e0e0',
                                       edgecolor='black', hatch='///'))

        # 상층 좌/우 슬래브
        ax.add_patch(patches.Rectangle((-self.run_lower - 500, self.rise - self.slab_thick),
                                       g['x_open_start'] - (-self.run_lower - 500), self.slab_thick,
                                       facecolor='#cccccc', edgecolor='black', hatch='///'))
        ax.add_patch(patches.Rectangle((g['x_open_end'], self.rise - self.slab_thick),
                                       (wp_x + self.run_upper + 500) - g['x_open_end'], self.slab_thick,
                                       facecolor='#cccccc', edgecolor='black', hatch='///'))

        # 트러스 본체
        tx = [-self.run_lower, 0, wp_x, wp_x + self.run_upper, wp_x + self.run_upper, wp_x + 300, 300, -self.run_lower]
        ty = [0, 0, self.rise, self.rise, self.rise - 1050, self.rise - 1050, -1050, -1050]
        ax.fill(tx, ty, color='#d9edf7', edgecolor='#005580', lw=2, alpha=0.8)

        # Head Room 체크선
        hx = g['head_check_x']
        hy = hx * tan_a
        ax.annotate('', xy=(hx, self.rise - self.slab_thick), xytext=(hx, hy),
                    arrowprops=dict(arrowstyle='<->', color='green', lw=2))
        ax.text(hx - 150, (self.rise - self.slab_thick + hy) / 2, f"Head\n{self.head_room}", color='green', ha='right',
                fontsize=8, fontweight='bold')

        ax.set_aspect('equal')
        ax.set_xlim(-self.run_lower - 500, wp_x + self.run_upper + 500)
        ax.set_ylim(-1400, self.rise + 1000)
        ax.set_title("2. Longitudinal Section (Head Room Check)", fontweight='bold')
        ax.grid(True, linestyle=':', alpha=0.5)

    def _draw_cross_section(self, ax):
        g = self.geo
        w2, w3, w4, w5 = self.dims['W2'], self.dims['W3'], self.dims['W4'], self.dims['W5']
        open_w = g['open_width']
        rebate_w = g['rebate_width']
        girder_w, girder_d = 500, 700
        total_w = open_w + (girder_w * 2) + 1200

        # 좌/우 구조 보 (턱 내림 포함)
        left_pts = [(-open_w / 2 - girder_w, 0), (-rebate_w / 2, 0), (-rebate_w / 2, -self.rebate_depth),
                    (-open_w / 2, -self.rebate_depth), (-open_w / 2, -girder_d), (-open_w / 2 - girder_w, -girder_d)]
        right_pts = [(-x, y) for x, y in left_pts]
        ax.add_patch(patches.Polygon(left_pts, closed=True, facecolor='#bdbdbd', edgecolor='black', hatch='\\\\\\'))
        ax.add_patch(patches.Polygon(right_pts, closed=True, facecolor='#bdbdbd', edgecolor='black', hatch='\\\\\\'))

        # 배치된 대수만큼 트러스/날개/난간 반복 그리기
        for cy in g['centers_y']:
            ax.add_patch(patches.Rectangle((cy - w4 / 2, -self.truss_depth), w4, self.truss_depth, facecolor='#d9edf7',
                                           edgecolor='#005580', lw=1.8))
            # 날개 브래킷 (외곽 끝단 기준)
            ax.add_patch(patches.Rectangle((cy - w5 / 2, -self.rebate_depth), (w5 - w4) / 2, 180, facecolor='red',
                                           edgecolor='black'))
            ax.add_patch(patches.Rectangle((cy + w4 / 2, -self.rebate_depth), (w5 - w4) / 2, 180, facecolor='red',
                                           edgecolor='black'))
            # 발판 및 난간
            ax.add_patch(patches.Rectangle((cy - self.step_width / 2, 0), self.step_width, 40, facecolor='#555555'))
            for s in [-1, 1]:
                ax.add_patch(patches.Rectangle((cy + s * (w2 / 2) - 10, 0), 20, 940, facecolor='#a6e1ec', alpha=0.6))
                ax.add_patch(patches.Rectangle((cy + s * (w3 / 2) - 35, 940), 70, 60, facecolor='#222222'))

        ax.axhline(0, color='green', linestyle='-.', lw=1)
        ax.set_aspect('equal')
        ax.set_xlim(-total_w / 2, total_w / 2)
        ax.set_ylim(-self.truss_depth - 300, 1250)
        ax.set_title("3. Cross Section (Support Brackets & Girder Rebate)", fontweight='bold')
        ax.grid(True, linestyle=':', alpha=0.5)


# ==========================================
# 실행 예시
# ==========================================
if __name__ == "__main__":
    # 층고 4.5m, 슬래브 500mm, W1000 모델 2대 병렬 배치
    esc = EscalatorGenerator(
    rise=4500,
    slab_thick=500,
    step_width=1000,
    angle_deg=30,
    layout='parallel',
    gap_between=400
    )
    # 1. 자동 계산된 제원 및 좌표 데이터 출력 (JSON/API 응답용)
    import pprint
    pprint.pprint(esc.get_summary())
    # 2. 평면도 + 종단면도 + 횡단면도 한 번에 띄우기
    esc.plot_all_views()