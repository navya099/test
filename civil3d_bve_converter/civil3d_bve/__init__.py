"""Civil 3D LandXML -> openBVE 선형 변환.

    from civil3d_bve import convert
    result = convert('선형.xml')                     # 파일을 쓰지 않는다
    result = convert(['8공구.xml', '9공구.xml'], 'out/평면선형')
    layout = convert_layout(result, '배선.xml', 'out/배선.txt')     # 부본선을 .rail 로
"""
from .core import (BLOCK, TOLERANCE, BVEBlock, BVENode, ConversionResult, JoinedAlignment, LandXMLAlignment,
                   alignment_names, convert, load_alignment)
from .compose import ComposedAlignment, load_composition
from .detour import Detour, apply_detours
from .layout import LayoutResult, RailPoint, Siding, convert_layout

__all__ = ['BLOCK', 'TOLERANCE', 'BVEBlock', 'BVENode', 'ComposedAlignment', 'ConversionResult', 'Detour', 'JoinedAlignment', 'LandXMLAlignment', 'LayoutResult',
           'RailPoint', 'Siding', 'alignment_names', 'apply_detours', 'convert', 'convert_layout', 'load_alignment', 'load_composition']
__version__ = '1.3.0'
