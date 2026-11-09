"""Campfire PRODUCT CSV compatibility; never promote backend amounts to UI prices.

Contract: campfire-code/meituan-store-collector core/Export.kt,
commit 06c2b595e937ff37d0ac01fc64232869d1917f32 (MIT).
Only authorized product exports are accepted; orders/finance/reviews are excluded.
"""
import csv
import hashlib
import io
from datetime import datetime
from pathlib import Path
from .normalizer import classify_beer,money
from .store import connect,digest,rows

PROJECT='https://github.com/campfire-code/meituan-store-collector'
HEADERS=['门店','门店状态','日期','商品名','状态','月售','库存','价格','原价','折扣','标签','首次采集','最近采集']


def import_product_csv(path:Path,district_code:str,observed_at:str,*,authorized=False):
    if not authorized:raise ValueError('authorized_merchant_export_required')
    observed=datetime.fromisoformat(observed_at)
    if observed.utcoffset() is None:raise ValueError('observed_at_requires_timezone')
    districts=rows("SELECT parent_code FROM areas WHERE code=? AND level='district'",(district_code,))
    if not districts:raise ValueError('unknown_sichuan_district')
    raw=path.read_bytes()
    if len(raw)>20_000_000:raise ValueError('export_too_large')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''))
    if reader.fieldnames!=HEADERS:raise ValueError('not_a_campfire_product_export')
    source_hash=hashlib.sha256(raw).hexdigest();records=list(reader)
    prepared=[]
    for index,row in enumerate(records,2):
        if None in row or any(v is None for v in row.values()):raise ValueError('malformed_export_row')
        shop=row['门店'].strip();name=row['商品名'].strip()
        if not shop or not name or shop=='未指定门店':raise ValueError('export_shop_and_product_required')
        origin='synthetic' if any(marker in shop+name for marker in ('示例','演示','非真实')) else 'user_import'
        prepared.append((digest('campfire-product',source_hash,index,district_code,observed_at),PROJECT,source_hash,index,
                         districts[0]['parent_code'],district_code,observed_at,shop,name,classify_beer(name),
                         row['价格'],money(row['价格']),row['原价'],row['月售'],row['库存'],row['状态'],origin,'merchant_export_unverified'))
    with connect() as db:
        before=db.total_changes
        db.executemany('INSERT OR IGNORE INTO merchant_export_observations VALUES('+','.join('?' for _ in range(18))+')',prepared)
        inserted=db.total_changes-before
    return {'rows_received':len(prepared),'rows_inserted':inserted,'source_sha256':source_hash,
            'synthetic_rows':sum(r[-2]=='synthetic' for r in prepared),'qualified_prices_created':0,
            'channel_verified':False,'delivery_location_verified':False}
