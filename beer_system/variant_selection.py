"""Read the observed colored selection state when Android AX says false.

Screenshot analysis only: original evidence files are never altered. A grayscale
or unfamiliar state is not treated as a selected option.
"""
import re
import xml.etree.ElementTree as ET
from PIL import Image
from .cart_breakdown import texts


def option_visual_states(xml,image_path,groups):
    root=ET.fromstring(xml);parents={c:p for p in root.iter() for c in p};result={}
    with Image.open(image_path) as source:
        picture=source.convert('RGB')
        for group in groups:
            headings=[n for n in root.iter() if re.fullmatch(re.escape(group['name'])+r'\s*\(\d+\)',n.get('text',''))]
            if len(headings)!=1:raise ValueError('option_heading_not_unique')
            scope=headings[0]
            while scope in parents and not all(v in texts(scope) for v in group['options']):scope=parents[scope]
            result[group['name']]={}
            for value in group['options']:
                nodes=[n for n in scope.iter() if n.get('text')==value]
                if len(nodes)!=1:raise ValueError('option_label_not_unique')
                node=nodes[0];label=tuple(map(int,re.findall(r'\d+',node.get('bounds',''))))
                if len(label)!=4:raise ValueError('option_label_bounds_missing')
                control=node;box=None
                while control in parents and control is not scope:
                    bounds=tuple(map(int,re.findall(r'\d+',control.get('bounds',''))))
                    if texts(control)!=[value]:break
                    if len(bounds)==4 and bounds[2]-bounds[0]>=label[2]-label[0]+16 and bounds[3]-bounds[1]>=label[3]-label[1]+8:
                        box=bounds;break
                    control=parents[control]
                if box is None or not (0<=box[0]<box[2]<=picture.width and 0<=box[1]<box[3]<=picture.height):
                    raise ValueError('option_control_bounds_unverified')
                pixels=list(picture.crop(box).get_flattened_data())
                colored=sum(max(p)-min(p)>=25 and max(p)>=160 for p in pixels)/len(pixels)
                selected=True if colored>=.02 else False if colored<=.005 else None
                result[group['name']][value]={'selected':selected,'colored_fraction':colored,'bounds':box}
    return result
