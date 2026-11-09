"""Offline price-badge audit for validated product captures; never promotes prices."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from .evidence import read_capture
from .flash_store_menu import product_menu_scope, menu_visible_bottom
from .normalizer import money
from .price_quality import policy
from .probe import BLOCK_WORDS
from .registry_run import read_csv, write_csv
from .retail_observations import parse_retail_cards, profile
from .settings import ROOT


def analyze_region(ocr, bounds, expected_price):
    left,top,right,bottom=bounds
    selected=[]
    for line in ocr['lines']:
        words=[word['text'] for word in line['words']
               if left<=word['x']+word['width']/2<right and top<=word['y']+word['height']/2<bottom]
        if words:selected.append(''.join(words))
    text='|'.join(selected)
    conditions=[label for label in policy()['exclusive_labels'] if label in text]
    conditions+=re.findall(r'(?:第|前|买)\d+(?:瓶|罐|听|件|桶)',text)
    visible_prices=[money(p.replace('·','.').replace('．','.').replace('。','.'))
                    for p in re.findall(r'[¥￥](\d+(?:[.·．。]\d{1,2})?)',text)]
    matched=money(expected_price) is not None and money(expected_price) in visible_prices
    return {'ocr_card_text':text,'ocr_condition_labels':'|'.join(dict.fromkeys(conditions)),
            'ocr_visible_price_candidates':'|'.join(dict.fromkeys(p for p in visible_prices if p is not None)),
            'ocr_numeric_readback_matches':matched,
            'ocr_decision':'conditional_label_visible_do_not_promote' if conditions else 'requires_human_review_not_price_approval'}


def capture_regions(xml):
    scope=product_menu_scope(xml)
    if scope is None:raise ValueError('ocr_product_pane_not_verified')
    regions={}
    bottom=menu_visible_bottom(xml)
    for card in scope:
        numbers=re.findall(r'-?\d+',card.get('bounds') or '')
        if len(numbers)!=4:continue
        bounds=tuple(map(int,numbers));bounds=(bounds[0],bounds[1],bounds[2],min(bounds[3],bottom))
        if bounds[2]<=bounds[0] or bounds[3]<=bounds[1]:continue
        copied=deepcopy(card)
        for parent in list(copied.iter()):
            for child in list(parent):
                if child.get('class')=='androidx.recyclerview.widget.RecyclerView':parent.remove(child)
        root=ET.Element('hierarchy');listing=ET.SubElement(root,'node',{'class':'androidx.recyclerview.widget.RecyclerView'});listing.append(copied)
        products=parse_retail_cards(ET.tostring(root,encoding='unicode'))
        if len(products)==1:regions.setdefault(products[0]['product_name_raw'],[]).append(bounds)
    return regions


def ocr_capture(evidence_id, cache_folder):
    if not evidence_id.isalnum():raise ValueError('invalid_ocr_evidence_id')
    path=ROOT/'data/captures'/(evidence_id+'.xml')
    xml,metadata=read_capture(path);cfg=profile()
    if (metadata['source']!='live_ui' or metadata['channel']!='flash'
        or metadata['stage'] not in {'flash_liquor_store_entry','flash_liquor_menu_scroll','flash_liquor_menu_category'}
        or metadata['package']!=cfg['package_name'] or metadata['activity']!=cfg['activity']
        or metadata['app_version']!=cfg['app_version']):raise ValueError('ocr_capture_not_verified_product_menu')
    regions=capture_regions(xml)
    if not regions:raise ValueError('ocr_capture_has_no_supported_product_regions')
    cache_path=cache_folder/(evidence_id+'.json')
    result=json.loads(cache_path.read_text(encoding='utf-8')) if cache_path.exists() else {}
    if result.get('source_png_sha256')!=metadata['screenshot_sha256']:
        completed=subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/ocr_capture_windows.ps1'),
                                  '-InputImage',str(path.with_suffix('.png'))],capture_output=True,encoding='utf-8',errors='replace',timeout=60)
        if completed.returncode:raise ValueError('windows_ocr_failed')
        result=json.loads(completed.stdout)
        # Block text is for refusing the source, never solving a challenge.
        normalized=''.join(''.join(line['text'].split()) for line in result['lines'])
        if any(word in normalized for word in BLOCK_WORDS) or 'H403' in normalized:
            raise ValueError('ocr_block_markers_source_requires_manual_review')
        result['source_png_sha256']=metadata['screenshot_sha256']
        result['source_xml_sha256']=metadata['sha256']
        cache_path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result,regions


def audit_run(directory, *, evidence_limit=None):
    directory=Path(directory);cache_folder=directory/'ocr';cache_folder.mkdir(exist_ok=True)
    records=read_csv(directory/'本批次价格审计.csv');cache={};out=[]
    for row in records:
        if row.get('price_mapping_basis')!='native_price_regions_visual_labels_unreviewed':continue
        evidence_id=row['evidence_id']
        if evidence_id not in cache:
            if evidence_limit is not None and len(cache)>=evidence_limit:continue
            try:cache[evidence_id]=ocr_capture(evidence_id,cache_folder)
            except (ValueError,FileNotFoundError,subprocess.TimeoutExpired) as error:cache[evidence_id]=str(error)
        result={'observation_id':row['observation_id'],'evidence_id':evidence_id,'store':row['store'],'name':row['name'],
                'observed_price_raw':row['price_raw'],'observed_numeric_candidate':row['price'],
                'original_price_candidate':row['original_price'],'ocr_decision':'requires_human_review_not_price_approval'}
        captured=cache[evidence_id]
        if isinstance(captured,str):result['ocr_error']=captured
        else:
            ocr,regions=captured;matching=regions.get(row['name'],[])
            if len(matching)!=1:result['ocr_error']='product_region_not_unique_or_not_visible'
            else:result.update(analyze_region(ocr,matching[0],row['price']))
        out.append(result)
    fields=['observation_id','evidence_id','store','name','observed_price_raw','observed_numeric_candidate',
            'original_price_candidate','ocr_card_text','ocr_condition_labels','ocr_visible_price_candidates',
            'ocr_numeric_readback_matches','ocr_decision','ocr_error']
    write_csv(directory/'本批次OCR价格复核.csv',out,fields)
    return {'audited_observations':len(out),'evidence_frames':len(cache),
            'conditional_label_rows':sum(bool(r.get('ocr_condition_labels')) for r in out),'prices_automatically_promoted':0}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run-directory',type=Path,required=True)
    parser.add_argument('--evidence-limit',type=int)
    args=parser.parse_args()
    print(json.dumps(audit_run(args.run_directory,evidence_limit=args.evidence_limit),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
