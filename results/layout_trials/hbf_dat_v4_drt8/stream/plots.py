"""Render one overview and eight exact-coordinate crops from the verified trial GDS."""
from pathlib import Path
from hashlib import sha256
import json
import re
import sys
import klayout.db as db
import klayout.lay as lay


def digest(file):
    h = sha256()
    with file.open('rb') as data:
        for chunk in iter(lambda: data.read(1048576), b''):
            h.update(chunk)
    return h.hexdigest()


def draw(gds, markers, geometry, out):
    ref = json.loads(geometry.read_text())
    assert ref['gds_sha256'] == digest(gds)
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    assert top.name == 'hbf_dat'
    die = top.dbbox(layout.layer(235, 0))
    assert abs(die.width()-209.952)<0.001 and abs(die.height()-803.520)<0.001
    view = lay.LayoutView()
    for key, value in [('background-color', '#0b1a2c'), ('grid-visible','false'), ('text-visible','false')]:
        view.set_config(key, value)
    view.show_layout(layout, True)
    view.max_hier()
    colors = ['#637893','#68afff','#4ad5bb','#ffcb61','#ff805e','#ac91ff']
    def metal(limit):
        view.clear_layers()
        for index, color in enumerate(colors, start=2):
            if index > limit:
                break
            prop = lay.LayerProperties()
            prop.source_layer, prop.source_datatype = index*10, 0
            prop.fill_color = prop.frame_color = int(color[1:],16)
            prop.dither_pattern = 0
            prop.width = 0
            view.insert_layer(view.end_layers(), prop)
    def render(name, width, height, box):
        path = out / name
        view.save_image_with_options(str(path),width,height,0,1,0,box,False)
        print('PLOT',name, path.stat().st_size)
    metal(7)
    render('overview.png', 630, 2411, die)
    lines = markers.read_text().splitlines()
    assert len(lines) == 24
    rows=[]
    for i in range(0,24,3):
        kind = lines[i].split(': ')[1]
        layer = int(lines[i+2].split(' on Layer M')[1])
        boxes = list(map(float, re.findall(r'\d+\.\d+',lines[i+2])))
        assert len(boxes) == 4 and 2 <= layer <= 7
        x,y = (boxes[0]+boxes[2])/2, (boxes[1]+boxes[3])/2
        nets = re.findall(r'net:(\S+)',lines[i+1].replace('\\',''))
        metal(layer)
        name = f'case-{i//3+1}.png'
        box = db.DBox(x-1.12,y-.64,x+1.12,y+.64)
        render(name,896,512,box)
        rows.append(dict(kind=kind, layer=layer, nets=nets, bbox_um=boxes, center_um=[x,y],
                         crop_um=[box.left,box.bottom,box.right,box.top], file=name))
    (out/'plots.json').write_text(json.dumps(dict(colors=colors, rows=rows, gds_sha256=ref['gds_sha256'],
        original_markers_sha256=digest(markers), files={f.name:digest(f) for f in sorted(out.glob('*.png'))}), indent=2)+'\n')


if __name__ == '__main__':
    draw(*map(Path,sys.argv[1:]))
