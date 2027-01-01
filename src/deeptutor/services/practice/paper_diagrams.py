"""仅据题面显式条件绘制静态矢量图，不从答案反推标注。"""

import re

_EDGE_NAMES = ("AB", "AC", "BC", "BD", "CD", "CE", "DE", "DF", "EF")


def diagram(question):
    region = re.match(r"^区域 D 由抛物线 y = x² 与直线 y = ([234])x 围成。", question)
    if region:
        return ("area", int(region[1]))
    line = re.search(r"边与权值：([A-F0-9=，, ]+)。", question)
    if line:
        found = re.findall(r"([A-F][A-F])=([0-9]{1,3})(?!\d)", line[1])
        if tuple(s for s, _ in found) == _EDGE_NAMES:
            return ("network", found)
    return None


def draw_diagram(canvas, spec, x, y, width, label):
    """y 为图底边的 PDF 坐标；固定高度 145 pt。"""
    from reportlab.lib.colors import HexColor

    canvas.saveState()
    canvas.translate(x + width / 2, y)
    pen = HexColor("#25476A")
    sky = HexColor("#E2EFF8")
    teal = HexColor("#087375")
    canvas.setLineWidth(0.9)
    canvas.setStrokeColor(pen)
    if spec[0] == "area":
        a = spec[1]
        left, low, w, h = -92, 18, 142, 93
        path = canvas.beginPath()
        path.moveTo(left, low)
        path.lineTo(left+w, low+h)
        path.curveTo(left+w*2/3, low+h/3, left+w/3, low, left, low)
        canvas.setFillColor(sky)
        canvas.drawPath(path, stroke=0, fill=1)
        canvas.line(left-11, low, left+w+34, low)
        canvas.line(left, low-5, left, low+h+20)
        for dx in [-1,1]:
            canvas.line(left+w+34,low,left+w+29,low+dx*2)
            canvas.line(left,low+h+20,left+dx*2,low+h+15)
        label(94,low-3,"x")
        label(left-14,low+h+15,"y")
        label(left-13,low-9,"O")
        canvas.setLineWidth(1.4)
        canvas.line(left, low, left+w,low+h)
        canvas.setStrokeColor(teal)
        canvas.bezier(left,low,left+w/3,low,left+w*2/3,low+h/3,left+w,low+h)
        label(-72,87,f"y = {a}x")
        label(42,57,"y = x²")
        label(-20,50,"D")
        canvas.setFillColor(pen)
        canvas.circle(left+w,low+h,2.1,stroke=0,fill=1)
    else:
        nodes = dict(A=(-140,72), B=(-65,121), C=(-65,23),
                     D=(65,121), E=(65,23), F=(140,72))
        for (a,b), weight in spec[1]:
            x0,y0 = nodes[a]
            x1,y1 = nodes[b]
            canvas.line(x0,y0,x1,y1)
            xm,ym = (x0+x1)/2,(y0+y1)/2
            canvas.setFillColorRGB(1,1,1)
            canvas.rect(xm-10,ym-6,20,13,fill=1,stroke=0)
            label(xm-3*len(weight),ym-3,weight)
        for name,(xn,yn) in nodes.items():
            canvas.setFillColor(sky)
            canvas.circle(xn,yn,11,fill=1)
            label(xn-3.4,yn-3.5,name)
    canvas.restoreState()
