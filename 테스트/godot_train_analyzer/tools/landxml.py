"""Read the Civil 3D LandXML alignment elements used by the simulator."""

from bisect import bisect_right
from dataclasses import dataclass
import math
from xml.etree import ElementTree as ET


COORDINATE_TOLERANCE = 0.001
RENDER_ERROR_M = 0.001
PROFILE_ROUNDING_M = 1e-9


def number(value):
    result = float(value or "nan")
    if not math.isfinite(result):
        raise ValueError(f"expected a finite number, got {value!r}")
    return result


def pair(text):
    values = (text or "").split()
    if len(values) != 2:
        raise ValueError(f"expected two coordinates, got {text!r}")
    return tuple(map(number, values))


def xy(element, name):
    north, east = pair(element.findtext(f"{{*}}{name}"))
    return east, north


def tag(element):
    return element.tag.rsplit("}", 1)[-1]


def cubic_station_factor(squared_slope, parabola):
    # Integrate the cubic parabola's arc-length series through the slope^6 term.
    # Civil 3D Cubic (JP) uses only the first correction.
    k = squared_slope
    return 1.0 + k / 10.0 + (k * k * (-1.0 / 72.0 + k / 208.0) if parabola else 0.0)


def cubic_fraction(fraction, x, y, parabola):
    squared_slope = (3.0 * y / x) ** 2
    target = fraction * cubic_station_factor(squared_slope, parabola)
    u = fraction
    for _ in range(5):
        k = squared_slope * u ** 4
        derivative = 1.0 + k / 2.0 + (k * k * (-1.0 / 8.0 + k / 16.0) if parabola else 0.0)
        u -= (u * cubic_station_factor(k, parabola) - target) / derivative
    return u


def offset_cubic_station(u, slope, scale, offset):
    s = slope * u * u
    return scale * u * (1.0 + s * s / 10.0) - offset * math.atan(s)


def offset_cubic_fraction(fraction, slope, scale, offset):
    target = fraction * offset_cubic_station(1.0, slope, scale, offset)
    u = fraction
    for _ in range(5):
        s = slope * u * u
        derivative = scale * (1.0 + s * s / 2.0) - offset * (2.0 * slope * u) / (1.0 + s * s)
        u -= (offset_cubic_station(u, slope, scale, offset) - target) / derivative
    return min(1.0, max(0.0, u))


def clothoid_position(fraction, length, sweep, offset):
    # The offset curve's distance is length*u - offset*sweep*u².
    correction = offset * sweep
    station = fraction * (length - correction)
    terminal_rate = length - 2.0 * correction
    discriminant = (1.0 - fraction) * length * length + fraction * terminal_rate * terminal_rate
    u = 2.0 * station / (length + math.sqrt(discriminant))
    angle = sweep * u * u
    # Integrate the cosine and sine of the clothoid heading with power series.
    cos_term, sin_term = 1.0, angle
    along, cross = cos_term, sin_term / 3.0
    squared_angle = angle * angle
    for order in range(1, 12):
        cos_term *= -squared_angle / ((2 * order - 1) * (2 * order))
        sin_term *= -squared_angle / ((2 * order) * (2 * order + 1))
        along += cos_term / (4 * order + 1)
        cross += sin_term / (4 * order + 3)
    return (length * u * along - offset * math.sin(angle),
            length * u * cross + offset * (math.cos(angle) - 1.0), angle)


@dataclass
class Horizontal:
    start: float
    end: float
    first: tuple
    last: tuple
    shape: dict

    def evaluate(self, station):
        fraction = min(1.0, max(0.0, (station - self.start) / (self.end - self.start)))
        east, north, _, _ = self._position_tangent(fraction)
        return east, north

    def tangent(self, station):
        fraction = min(1.0, max(0.0, (station - self.start) / (self.end - self.start)))
        _, _, east, north = self._position_tangent(fraction)
        length = math.hypot(east, north)
        return east / length, north / length

    def clip(self, first, last):
        if first == self.start and last == self.end:
            return self
        shape = self.shape.copy()
        if shape["kind"] != "line":
            original_start = shape.get("fraction_start", 0.0)
            original_end = shape.get("fraction_end", 1.0)
            scale = (original_end - original_start) / (self.end - self.start)
            shape["fraction_start"] = original_start + (first - self.start) * scale
            shape["fraction_end"] = original_start + (last - self.start) * scale
        return Horizontal(first, last, self.evaluate(first), self.evaluate(last), shape)

    def _position_tangent(self, fraction):
        shape = self.shape
        if shape["kind"] == "line":
            east, north = (b - a for a, b in zip(self.first, self.last))
            return self.first[0] + fraction * east, self.first[1] + fraction * north, east, north
        left = shape.get("fraction_start", 0.0)
        right = shape.get("fraction_end", 1.0)
        fraction = left + (right - left) * fraction
        origin_e, origin_n = shape["origin"]
        axis_e, axis_n = shape["axis"]
        if shape["kind"] == "arc":
            sweep = shape["sweep"]
            sine, cosine = math.sin(fraction * sweep), math.cos(fraction * sweep)
            radial_e = axis_e * cosine - axis_n * sine
            radial_n = axis_e * sine + axis_n * cosine
            return origin_e + radial_e, origin_n + radial_n, -sweep * radial_n, sweep * radial_e
        if shape["kind"] == "clothoid":
            reverse = shape["reverse"]
            along, cross, angle = clothoid_position(1.0 - fraction if reverse else fraction,
                                                     shape["reference_length"], shape["sweep"], shape["offset"])
            cosine, sine = math.cos(angle), math.sin(angle)
            sign = -1.0 if reverse else 1.0
            return (origin_e + along * axis_e - cross * axis_n,
                    origin_n + along * axis_n + cross * axis_e,
                    sign * (cosine * axis_e - sine * axis_n),
                    sign * (cosine * axis_n + sine * axis_e))
        x, y = shape["x"], shape["y"]
        reverse = shape["reverse"]
        target = 1.0 - fraction if reverse else fraction
        offset = shape.get("offset", 0.0)
        slope_end = 3.0 * y / x
        if shape["kind"] == "offset_japanese_cubic":
            u = offset_cubic_fraction(target, slope_end, shape["station_scale"], offset)
        else:
            u = cubic_fraction(target, x, y, shape["kind"] == "cubic_parabola")
        along, cross = x * u, y * u ** 3
        slope = slope_end * u * u
        if offset:
            cosine = 1.0 / math.hypot(1.0, slope)
            along -= offset * slope * cosine
            cross += offset * (cosine - 1.0)
        sign = -1.0 if reverse else 1.0
        return (
            origin_e + along * axis_e - cross * axis_n,
            origin_n + along * axis_n + cross * axis_e,
            sign * (axis_e - slope * axis_n),
            sign * (axis_n + slope * axis_e),
        )

    def acceleration_bound(self):
        kind = self.shape["kind"]
        fraction_span = self.shape.get("fraction_end", 1.0) - self.shape.get("fraction_start", 0.0)
        length = (self.end - self.start) / fraction_span
        if kind == "line":
            return 0.0
        if kind == "arc":
            return math.hypot(*self.shape["axis"]) * (self.shape["sweep"] / length) ** 2
        if kind == "clothoid":
            sweep = self.shape["sweep"]
            return 2.0 * abs(sweep) / (self.shape["reference_length"] - 2.0 * self.shape["offset"] * sweep)
        x, y = self.shape["x"], abs(self.shape["y"])
        if kind == "offset_japanese_cubic":
            slope = 3.0 * y / x
            offset = abs(self.shape["offset"])
            scale = self.shape["station_scale"]
            angle_rate = 2.0 * slope
            angle_acceleration = angle_rate * (1.0 + 4.0 * slope * slope)
            min_rate = scale - offset * angle_rate
            max_acceleration = 2.0 * scale * slope * slope + offset * angle_acceleration
            position_rate = x * math.hypot(1.0, slope) + offset * angle_rate
            position_acceleration = x * angle_rate + offset * (angle_acceleration + angle_rate ** 2)
            return position_acceleration / min_rate ** 2 + position_rate * max_acceleration / min_rate ** 3
        c = (3.0 * y / x) ** 2 / 10.0
        du_max = (1.0 + c) / length
        ddu_max = 20.0 * c * du_max ** 2
        return math.hypot(x * ddu_max, y * (6.0 * du_max ** 2 + 3.0 * ddu_max))

    def export(self):
        return {"start": self.start, "end": self.end, "first": self.first, "last": self.last, **self.shape}


@dataclass
class Vertical:
    start: float
    end: float
    height: float
    grade: float
    quadratic: float = 0.0

    def evaluate(self, station):
        delta = station - self.start
        return self.height + delta * (self.grade + delta * self.quadratic)


@dataclass
class Alignment:
    name: str
    horizontal: list
    vertical: list

    def trim(self, first, last):
        if not self.horizontal[0].start <= first < last <= self.horizontal[-1].end:
            raise ValueError(f"{self.name}: trim range is outside the alignment")
        self.horizontal = [span.clip(max(first, span.start), min(last, span.end))
                           for span in self.horizontal if span.start < last and span.end > first]
        clipped = []
        for span in self.vertical:
            left, right = max(first, span.start), min(last, span.end)
            if left < right:
                grade = span.grade + 2.0 * span.quadratic * (left - span.start)
                clipped.append(Vertical(left, right, span.evaluate(left), grade, span.quadratic))
        self.vertical = clipped

    def render_stations(self, extra_stations=()):
        # A twice differentiable curve with |p''| ≤ M deviates at most M*h²/8
        # from its chord. Split at every horizontal and vertical transition first.
        boundaries = sorted({span.start for span in self.horizontal + self.vertical} | {self.horizontal[-1].end} | set(extra_stations))
        horizontal_ends = [span.end for span in self.horizontal]
        vertical_ends = [span.end for span in self.vertical]
        horizontal_index = vertical_index = 0
        for start, end in zip(boundaries, boundaries[1:]):
            horizontal_index = bisect_right(horizontal_ends, start, lo=horizontal_index)
            vertical_index = bisect_right(vertical_ends, start, lo=vertical_index)
            horizontal = self.horizontal[horizontal_index]
            vertical = self.vertical[vertical_index]
            acceleration = math.hypot(horizontal.acceleration_bound(), 2.0 * vertical.quadratic)
            count = max(1, math.ceil((end - start) * math.sqrt(acceleration / (8.0 * RENDER_ERROR_M))))
            for index in range(count):
                yield start + (end - start) * index / count, horizontal, vertical
        yield boundaries[-1], self.horizontal[-1], self.vertical[-1]

    def export(self):
        return {
            "version": 1,
            "horizontal": [span.export() for span in self.horizontal],
            "vertical": [vars(span) for span in self.vertical],
        }


def read_landxml(path, *, profile_tail_extension_m=0.0, profile_head_extension_m=0.0,
                 alignment_selector=None, allow_missing_profile=False):
    if any(not math.isfinite(value) or value < 0 for value in (profile_head_extension_m, profile_tail_extension_m)):
        raise ValueError("profile extensions must be finite and non-negative")
    try:
        root = ET.parse(path).getroot()
        if tag(root) != "LandXML" or root.get("version") != "1.2":
            raise ValueError("expected LandXML 1.2")
        metric = root.find("{*}Units/{*}Metric")
        if metric is None or metric.get("linearUnit") != "meter":
            raise ValueError("LandXML coordinates must be in metres")
        coordinate_system = root.find("{*}CoordinateSystem")
        wkt = coordinate_system.get("ogcWktCode") if coordinate_system is not None else None
        if not wkt:
            raise ValueError("CoordinateSystem ogcWktCode is missing")
        elements = root.findall("{*}Alignments/{*}Alignment")
        if isinstance(alignment_selector, str):
            elements = [element for element in elements if element.get("name") == alignment_selector]
            if len(elements) != 1:
                raise ValueError(f"expected one alignment named {alignment_selector!r}, found {len(elements)}; use its 1-based index")
        elif alignment_selector is not None:
            if not 1 <= alignment_selector <= len(elements):
                raise ValueError(f"alignment index {alignment_selector} is outside the LandXML file")
            elements = [elements[alignment_selector - 1]]
        alignments = [_read_alignment(element, profile_tail_extension_m, allow_missing_profile,
                                      profile_head_extension_m) for element in elements]
        if not alignments:
            raise ValueError("no alignment was found")
        return wkt, alignments
    except (ET.ParseError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error


def _read_alignment(element, profile_tail_extension_m, allow_missing_profile, profile_head_extension_m=0.0):
    name = element.get("name", "")
    if not name.strip():
        raise ValueError("alignment name is missing")
    for unsupported in ("StaEquation", "Cant", "Superelevation"):
        if element.find(f".//{{*}}{unsupported}") is not None:
            raise ValueError(f"{name}: {unsupported} is not supported")
    geometry = element.find("{*}CoordGeom")
    if geometry is None or not len(geometry):
        raise ValueError(f"{name}: CoordGeom is empty")
    current = number(element.get("staStart"))
    start = current
    horizontal = []
    for primitive in geometry:
        span = _read_horizontal(primitive, current)
        if horizontal and math.dist(horizontal[-1].last, span.first) > COORDINATE_TOLERANCE:
            raise ValueError(f"{name}: gap in horizontal geometry at {current:.6f} m")
        horizontal.append(span)
        current = span.end
    if abs(current - start - number(element.get("length"))) > COORDINATE_TOLERANCE:
        raise ValueError(f"{name}: horizontal length differs from the declared length")
    profiles = element.findall("{*}Profile/{*}ProfAlign")
    if not profiles and allow_missing_profile:
        return Alignment(name, horizontal, [])
    if len(profiles) != 1:
        raise ValueError(f"{name}: expected one design profile (ProfAlign)")
    return Alignment(name, horizontal, _read_vertical(profiles[0], start, current,
                                                       profile_head_extension_m, profile_tail_extension_m))


def _read_horizontal(element, station):
    kind = tag(element)
    length = number(element.get("length"))
    if length <= 0.0:
        raise ValueError(f"{kind}: non-positive length at {station:.6f} m")
    first, last = xy(element, "Start"), xy(element, "End")
    if kind == "Line":
        if abs(math.dist(first, last) - length) > COORDINATE_TOLERANCE:
            raise ValueError(f"line length differs from endpoints at {station:.6f} m")
        shape = {"kind": "line"}
    elif kind == "Curve" and element.get("crvType") == "arc":
        center = xy(element, "Center")
        radius = number(element.get("radius"))
        if radius <= 0.0 or any(abs(math.dist(center, point) - radius) > COORDINATE_TOLERANCE for point in (first, last)):
            raise ValueError(f"arc radius differs from coordinates at {station:.6f} m")
        axis = tuple(a - b for a, b in zip(first, center))
        shape = {"kind": "arc", "origin": center, "axis": axis, "sweep": _rotation(element) * length / radius}
    elif kind == "Spiral" and element.get("spiType") in ("japaneseCubic", "cubicParabola"):
        shape = _cubic_spiral(element, first, last, length)
    elif kind == "Spiral" and element.get("spiType") == "clothoid":
        shape = _clothoid(element, first, last, length)
    else:
        raise ValueError(f"unsupported horizontal geometry {kind} ({element.get('spiType') or element.get('crvType')})")
    span = Horizontal(station, station + length, first, last, shape)
    if any(math.dist(span.evaluate(s), p) > COORDINATE_TOLERANCE for s, p in ((span.start, first), (span.end, last))):
        raise ValueError(f"{kind}: evaluated geometry disagrees with endpoints at {station:.6f} m")
    return span


def _rotation(element):
    rotation = element.get("rot")
    if rotation not in ("cw", "ccw"):
        raise ValueError(f"invalid rotation {rotation!r}")
    return -1.0 if rotation == "cw" else 1.0


def _cubic_spiral(element, first, last, length):
    parabola = element.get("spiType") == "cubicParabola"
    radius_start = element.get("radiusStart")
    radius_end = element.get("radiusEnd")
    reverse = radius_end == "INF"
    if (radius_start == "INF") == reverse:
        raise ValueError("cubic spiral must meet a tangent at one end")
    if number(radius_start if reverse else radius_end) <= 0.0:
        raise ValueError("cubic spiral radius must be positive")
    origin = last if reverse else first
    pi = xy(element, "PI")
    offset = tuple(a - b for a, b in zip(pi, origin))
    norm = math.hypot(*offset)
    feature = element.find("{*}Feature[@code='OffsetData']")
    if not parabola and feature is not None:
        if norm <= 0.0:
            raise ValueError("offset cubic spiral tangent has zero length")
        axis = tuple(c / norm for c in offset)
        return _offset_japanese_cubic(element, feature, origin, first if reverse else last, axis, reverse, length)
    x, y = number(element.get("totalX")), number(element.get("totalY"))
    if x <= 0.0 or y <= 0.0 or norm <= 0.0 or y / x > (0.2 / 3.0 if parabola else 0.34):
        raise ValueError("invalid or unsupported cubic spiral parameters")
    if abs(x * cubic_station_factor((3.0 * y / x) ** 2, parabola) - length) > COORDINATE_TOLERANCE:
        raise ValueError("cubic spiral station length differs from exported offsets")
    sign = _rotation(element) * (-1.0 if reverse else 1.0)
    return {"kind": "cubic_parabola" if parabola else "japanese_cubic", "origin": origin,
            "axis": tuple(c / norm for c in offset), "x": x, "y": sign * y, "reverse": reverse}


def _offset_japanese_cubic(element, feature, origin, end, axis, reverse, length):
    properties = {p.get("label"): p.get("value") for p in feature.findall("{*}Property")}
    if number(properties.get("OffStartParam")) != 0.0 or number(properties.get("OffEndParam")) != 1.0:
        raise ValueError("offset cubic spiral must cover the full reference spiral")
    offset = number(properties.get("OffsetDistance")) * (1.0 if reverse else -1.0)
    sign = _rotation(element) * (-1.0 if reverse else 1.0)
    turn = sign * math.radians(number(element.get("theta")))
    # Remove the change in the normal offset at the curved end to recover the original cubic.
    east, north = (b - a for a, b in zip(origin, end))
    x = east * axis[0] + north * axis[1] + offset * math.sin(turn)
    y = north * axis[0] - east * axis[1] - offset * (math.cos(turn) - 1.0)
    if x <= 0.0 or y * sign <= 0.0 or abs(y / x) > 0.34:
        raise ValueError("invalid offset cubic spiral geometry")
    slope = 3.0 * y / x
    reference_length = number(properties.get("OriginalLength"))
    factor = cubic_station_factor(slope * slope, False)
    scale = reference_length / factor
    if scale <= 2.0 * abs(offset * slope) or abs(x * factor - reference_length) > COORDINATE_TOLERANCE:
        raise ValueError("offset cubic spiral reference length differs from its geometry")
    if abs(offset_cubic_station(1.0, slope, scale, offset) - length) > COORDINATE_TOLERANCE:
        raise ValueError("offset cubic spiral length differs from its reference and offset")
    return {"kind": "offset_japanese_cubic", "origin": origin, "axis": axis,
            "x": x, "y": y, "reverse": reverse, "offset": offset, "station_scale": scale}


def _clothoid(element, first, last, length):
    radius_start, radius_end = element.get("radiusStart"), element.get("radiusEnd")
    reverse = radius_end == "INF"
    if (radius_start == "INF") == reverse:
        raise ValueError("clothoid must meet a tangent at one end")
    radius = number(radius_start if reverse else radius_end)
    if radius <= 0.0:
        raise ValueError("clothoid radius must be positive")
    theta = element.get("theta")
    turn = math.radians(number(theta)) if theta is not None else length / (2.0 * radius)
    if not 0.0 < turn <= math.pi:
        raise ValueError("clothoid turn must be positive and at most 180 degrees")

    origin = last if reverse else first
    pi = xy(element, "PI")
    east, north = (a - b for a, b in zip(pi, origin))
    norm = math.hypot(east, north)
    if norm == 0.0:
        raise ValueError("clothoid tangent has zero length")
    direction = _rotation(element) * (-1.0 if reverse else 1.0)
    # Civil 3D offsets keep the same turn but change the length and terminal radius.
    reference_radius = length / turn - radius
    if reference_radius <= 0.0:
        raise ValueError("clothoid length, turn and radius are inconsistent")
    return {"kind": "clothoid", "origin": origin, "axis": (east / norm, north / norm),
            "reference_length": 2.0 * reference_radius * turn, "sweep": direction * turn,
            "offset": direction * (reference_radius - radius), "reverse": reverse}


def _read_vertical(profile, start, end, profile_head_extension_m, profile_tail_extension_m):
    pvis = []
    for node in profile:
        kind = tag(node)
        if kind not in ("PVI", "ParaCurve"):
            raise ValueError(f"unsupported design profile element {kind}")
        station, height = pair(node.text)
        length = number(node.get("length")) if kind == "ParaCurve" else 0.0
        if kind == "ParaCurve" and length <= 0.0:
            raise ValueError("parabolic profile curve must have positive length")
        pvis.append((station, height, length))
    if len(pvis) < 2 or pvis[0][2] or pvis[-1][2]:
        raise ValueError("design profile must begin and end with a PVI")
    head_gap, tail_gap = pvis[0][0] - start, end - pvis[-1][0]
    if (head_gap > max(COORDINATE_TOLERANCE, profile_head_extension_m)
            or tail_gap > max(COORDINATE_TOLERANCE, profile_tail_extension_m)):
        raise ValueError(f"design profile endpoints do not match the alignment "
                         f"(head gap {head_gap:.6f} m, tail gap {tail_gap:.6f} m)")
    return vertical_spans(pvis, start, end)


def vertical_spans(pvis, start, end):
    grades = []
    for (a, za, _), (b, zb, _) in zip(pvis, pvis[1:]):
        if b <= a:
            raise ValueError("design profile stations must increase")
        grades.append((zb - za) / (b - a))
    spans = []
    position = min(start, pvis[0][0])
    for index, (station, height, length) in enumerate(pvis[1:], 1):
        incoming = grades[index - 1]
        pvc = max(end, station) if index == len(pvis) - 1 else station - length / 2.0
        if pvc < position - PROFILE_ROUNDING_M:
            raise ValueError(f"overlapping vertical curves at {station:.6f} m")
        pvc = max(pvc, position)
        if pvc > position:
            spans.append(Vertical(position, pvc, height + incoming * (position - station), incoming))
        position = pvc
        if length:
            pvt = station + length / 2.0
            coefficient = (grades[index] - incoming) / (2.0 * length)
            spans.append(Vertical(pvc, pvt, height - incoming * length / 2.0, incoming, coefficient))
            position = pvt
    clipped = []
    for span in spans:
        left, right = max(start, span.start), min(end, span.end)
        if left < right:
            grade = span.grade + 2.0 * span.quadratic * (left - span.start)
            clipped.append(Vertical(left, right, span.evaluate(left), grade, span.quadratic))
    return clipped
