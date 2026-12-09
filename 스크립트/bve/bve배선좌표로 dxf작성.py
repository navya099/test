import random
import ezdxf

def read_coordinates(file_path):
    with open(file_path, 'r') as file:
        lines = file.readlines()
        
    coordinates = []
    for line in lines:
        parts = line.strip().split(',')
        if len(parts) == 7:
            station = float(parts[0].strip())
            railindex = int(parts[1].strip())
            x = float(parts[2].strip())
            y = float(parts[3].strip())
            z = float(parts[4].strip())
            is_visible = True if parts[5].strip() == '1' else False
            coordinates.append((station, railindex, x, y, z, is_visible))  # Corrected order of z and y
            
    return coordinates


def create_dxf(coordinates, output_path):
    doc = ezdxf.new(dxfversion='R2010')
    msp = doc.modelspace()

    # 레이어 및 색상 처리
    used_colors = set()
    aci_colors = list(range(256))
    aci_colors.remove(10)  # 10번 컬러는 사용하지 않음

    def get_random_color():
        while True:
            color = random.choice(aci_colors)
            if color not in used_colors:
                used_colors.add(color)
                return color

    # railindex별로 먼저 그룹화 (측점 순서 유지)
    grouped = {}
    for station, railindex, x, y, z, is_visible in coordinates:
        if railindex not in grouped:
            grouped[railindex] = []
        grouped[railindex].append((station, x, y, z, is_visible))

    # Create layers and add polylines for each railindex
    for railindex, items in grouped.items():
        segments = []
        current_seg = []
        stationtexts = []

        for station, x, y, z, is_visible in items:
            if is_visible:
                current_seg.append((x, y, z))
                stationtexts.append((station, x, y))
            else:
                # 직전까지 그려지던 레일이 있었다면(.railend 지점), 끝점으로 추가하고 세그먼트 종료
                if current_seg:
                    current_seg.append((x, y, z))
                    stationtexts.append((station, x, y))
                    segments.append(current_seg)
                    current_seg = []

        if current_seg:
            segments.append(current_seg)

        if not segments:
            continue

        layer_name = f"rail {railindex}"
        layer_color = get_random_color()
        doc.layers.new(name=layer_name, dxfattribs={'color': layer_color})

        # 끊어진 구간(세그먼트)별로 3D 폴리라인 생성
        for seg in segments:
            if len(seg) >= 2:
                msp.add_polyline3d(seg, dxfattribs={'layer': layer_name})

        # 각 station 위치에 텍스트 추가
        for station, x, y in stationtexts:
            msp.add_text(str(station), dxfattribs={'height': 4, 'layer': layer_name, 'insert': (x, y)})

    doc.saveas(output_path)
    print(f"DXF file created successfully at {output_path}")

def main():
    input_file = 'c:/temp/rail_info.txt'
    output_file = 'c:/temp/rail_info.dxf'
    
    coordinates = read_coordinates(input_file)
    create_dxf(coordinates, output_file)

if __name__ == "__main__":
    main()
