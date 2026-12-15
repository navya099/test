"""GUI-03-A: generate two independent straight offset alignments for RailwaySurvey.

Positive lateral offset is right of increasing source STA. Curves and angular
joins are deliberately rejected, never approximated. Profiles are not copied.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from landxml import COORDINATE_TOLERANCE, read_landxml

NS = 'http://www.landxml.org/schema/LandXML-1.2'


def q(tag):
    return f'{{{NS}}}{tag}'


def finite(value, label):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f'{label}: finite number required')
    return value


def select_alignment(source, selector):
    _, entries = read_landxml(source, alignment_selector=selector, allow_missing_profile=True)
    if len(entries) != 1:
        raise ValueError('Select exactly one alignment by name or 1-based index.')
    return entries[0]


def straight_spans(alignment, trim=None):
    first, last = alignment.horizontal[0].start, alignment.horizontal[-1].end
    a, b = (first, last) if trim is None else (finite(trim[0], 'start'), finite(trim[1], 'end'))
    if not first <= a < b <= last:
        raise ValueError(f'Trim must be within {first:.6f} to {last:.6f} m.')
    spans = [s.clip(max(a, s.start), min(b, s.end)) for s in alignment.horizontal
             if s.start < b and s.end > a]
    for span in spans:
        if span.shape['kind'] != 'line':
            raise ValueError(f'GUI-03-A supports straight spans only: {span.shape["kind"]} at STA {span.start:.3f}. Select a straight trim range.')
    for left, right in zip(spans, spans[1:]):
        if math.dist(left.tangent(left.end), right.tangent(right.start)) > 1e-8:
            raise ValueError(f'Angular straight-line join at STA {right.start:.3f} is not supported.')
    return spans


def generate(source, output, *, selector=None, spacing=4.4, up_side='left',
             up_start=0.0, down_start=0.0, trim=None, up_name='상선', down_name='하선'):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.suffix.lower() != '.xml' or output.exists():
        raise ValueError('Select a new .xml output file; existing files are not overwritten.')
    spacing = finite(spacing, 'spacing')
    if spacing <= 0 or up_side not in ('left', 'right'):
        raise ValueError('Spacing must be positive and up side must be left or right.')
    if not up_name.strip() or not down_name.strip() or up_name == down_name:
        raise ValueError('Two distinct non-empty alignment names are required.')
    starts = (finite(up_start, 'up start'), finite(down_start, 'down start'))
    alignment = select_alignment(source, selector)
    spans = straight_spans(alignment, trim)
    original = ET.parse(source).getroot()
    ET.register_namespace('', NS)
    root = ET.Element(q('LandXML'), version='1.2')
    # Copy CRS and units without copying source project paths or station metadata.
    for tag in ('Units', 'CoordinateSystem'):
        root.append(deepcopy(original.find(f'{{*}}{tag}')))
    group = ET.SubElement(root, q('Alignments'), name='Offsets')
    sign = -1 if up_side == 'left' else 1
    specs = ((up_name, sign * spacing / 2, starts[0]), (down_name, -sign * spacing / 2, starts[1]))
    expected = []
    for name, offset, start in specs:
        coordinates = []
        for span in spans:
            te, tn = span.tangent(span.start)
            points = [(e + offset * tn, n - offset * te) for e, n in (span.first, span.last)]
            if coordinates:
                if math.dist(coordinates[-1], points[0]) > COORDINATE_TOLERANCE:
                    raise ValueError('Offset join exceeds the original engine tolerance.')
            else:
                coordinates.append(points[0])
            coordinates.append(points[1])
        lengths = [math.dist(a, b) for a, b in zip(coordinates, coordinates[1:])]
        if any(length <= 0 for length in lengths):
            raise ValueError('Degenerate offset segment.')
        length = sum(lengths)
        entry = ET.SubElement(group, q('Alignment'), name=name, staStart=repr(start), length=repr(length))
        geom = ET.SubElement(entry, q('CoordGeom'))
        for a, b, segment_length in zip(coordinates, coordinates[1:], lengths):
            direction = math.degrees(math.atan2(b[1]-a[1], b[0]-a[0])) % 360
            line = ET.SubElement(geom, q('Line'), length=repr(segment_length), dir=repr(direction))
            for tag, (east, north) in (('Start', a), ('End', b)):
                ET.SubElement(line, q(tag)).text = f'{north:.12f} {east:.12f}'
        expected.append((name, offset, start, length))
    ET.indent(root, space='  ')
    data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    # Round-trip through the canonical parser before creating the final file.
    with TemporaryDirectory() as folder:
        candidate = Path(folder) / 'candidate.xml'
        candidate.write_bytes(data)
        _, tracks = read_landxml(candidate, allow_missing_profile=True)
        for track, (name, offset, start, length) in zip(tracks, expected):
            if track.name != name or track.vertical or len(track.horizontal) != len(spans):
                raise ValueError('Unexpected round-trip alignment structure.')
            if abs(track.horizontal[-1].end - start - length) > COORDINATE_TOLERANCE:
                raise ValueError('Round-trip station length mismatch.')
            for ref, target in zip(spans, track.horizontal):
                for fraction in (0.0, 0.5, 1.0):
                    sta = ref.start + fraction * (ref.end - ref.start)
                    e, n = ref.evaluate(sta)
                    te, tn = ref.tangent(sta)
                    actual = target.evaluate(target.start + fraction * (target.end - target.start))
                    if math.dist(actual, (e + offset * tn, n - offset * te)) > COORDINATE_TOLERANCE:
                        raise ValueError('Round-trip offset geometry mismatch.')
    with output.open('xb') as stream:
        stream.write(data)
    return expected


def launch_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from landxml_gui import AlignmentPicker

    app = tk.Tk()
    app.title('RailwaySurvey | GUI-03-A 직선 복선 생성')
    app.columnconfigure(0, weight=1)
    picker = AlignmentPicker(app, '기준 LandXML (종단 원본 보존)')
    picker.grid(row=0, column=0, sticky='ew', padx=10, pady=10)
    fields = ttk.Frame(app, padding=10)
    fields.grid(row=1, column=0, sticky='ew')
    fields.columnconfigure(1, weight=1)
    values = {}
    for i, (key, label, default) in enumerate((
            ('first', '원본 Trim 시작(m)', ''), ('last', '원본 Trim 끝(m)', ''),
            ('spacing', '궤도 중심 간격(m)', '4.4'), ('up_start', '상선 시작 STA(m)', '0'),
            ('down_start', '하선 시작 STA(m)', '0'), ('up_name', '상선 이름', '상선'),
            ('down_name', '하선 이름', '하선'))):
        values[key] = tk.StringVar(value=default)
        ttk.Label(fields, text=label).grid(row=i, column=0, sticky='w', pady=3)
        ttk.Entry(fields, textvariable=values[key]).grid(row=i, column=1, sticky='ew', padx=8)
    side = tk.StringVar(value='left')
    ttk.Label(fields, text='측점 증가 방향 기준 상선 위치').grid(row=7, column=0, sticky='w')
    ttk.Combobox(fields, textvariable=side, values=('left', 'right'), state='readonly').grid(row=7, column=1, sticky='ew', padx=8)

    def suggest():
        try:
            spec = picker.spec()
            alignment = select_alignment(spec['path'], spec['index'])
            span = next((s for s in alignment.horizontal if s.shape['kind'] == 'line'), None)
            if span is None:
                raise ValueError('직선 구간이 없습니다.')
            values['first'].set(repr(span.start))
            values['last'].set(repr(span.end))
        except (ValueError, OSError, ET.ParseError) as error:
            messagebox.showerror('선형 확인', str(error))

    def run():
        try:
            spec = picker.spec()
            args = {k: v.get().strip() for k, v in values.items()}
            first, last = args.pop('first'), args.pop('last')
            if bool(first) != bool(last):
                raise ValueError('Trim 시작과 끝을 모두 지정하세요.')
            output = filedialog.asksaveasfilename(defaultextension='.xml', filetypes=[('LandXML', '*.xml')])
            if not output:
                return
            result = generate(spec['path'], output, selector=spec['index'], up_side=side.get(),
                              trim=(first, last) if first else None, **args)
            messagebox.showinfo('생성 완료', '\n'.join(f'{name}: L={length:.3f}m / offset={offset:+.3f}m' for name, offset, _, length in result)
                                + '\n\nGUI-01에서 원본을 기준선, 생성 XML의 1번/2번을 상선/하선으로 선택하세요.')
        except (ValueError, OSError, ET.ParseError) as error:
            messagebox.showerror('생성 실패', str(error))

    ttk.Button(fields, text='첫 직선 구간 자동 선택', command=suggest).grid(row=8, column=0, pady=10)
    ttk.Button(fields, text='복선 LandXML 생성', command=run).grid(row=8, column=1, pady=10)
    ttk.Label(app, text='A 단계: 직선 전용. 곡선 포함 구간은 생성하지 않습니다. 종단은 GUI-01에서 참조합니다.').grid(row=2, column=0, padx=10, pady=(0, 12))
    app.mainloop()


def main():
    if len(sys.argv) == 1:
        launch_gui()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument('--index', type=int)
    choice.add_argument('--alignment')
    parser.add_argument('--trim', nargs=2, type=float, metavar=('START', 'END'))
    parser.add_argument('--spacing', type=float, default=4.4)
    parser.add_argument('--up-side', choices=('left', 'right'), default='left')
    parser.add_argument('--up-start', type=float, default=0)
    parser.add_argument('--down-start', type=float, default=0)
    parser.add_argument('--up-name', default='상선')
    parser.add_argument('--down-name', default='하선')
    args = vars(parser.parse_args())
    index, name = args.pop('index'), args.pop('alignment')
    try:
        for track, offset, start, length in generate(selector=index if index is not None else name, **args):
            print(f'{track}: offset={offset:+.3f}m, STA={start:.3f}~{start+length:.3f}, L={length:.3f}m')
    except (ValueError, OSError, ET.ParseError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
