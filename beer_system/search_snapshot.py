"""User-supplied search dictionary -> provenance staging. Never calls its API."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator, model_validator
from .settings import ROOT
from .normalizer import classify_beer
from .merchant_focus import classify_merchant
from .store import connect,digest,now


class SearchProduct(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    name:StrictStr=Field(min_length=1,max_length=2000)
    store:StrictStr=Field(min_length=1,max_length=500)
    price:StrictStr|None=None
    original_price:StrictStr|None=None
    sales:StrictStr|None=None
    delivery:StrictStr|None=None
    spu_id:StrictStr|None=Field(default=None,max_length=128)
    sku_id:StrictStr|None=Field(default=None,max_length=128)
    image:StrictStr|None=Field(default=None,max_length=4000)

    @field_validator('name','store','spu_id','sku_id')
    @classmethod
    def nonblank(cls,value):
        if value is not None and not value.strip():raise ValueError('blank_identity')
        return value

    @field_validator('price','original_price')
    @classmethod
    def exact_amount(cls,value):
        if value is not None and not re.fullmatch(r'\d{1,12}(?:\.\d{1,2})?',value):
            raise ValueError('price_requires_nonnegative_decimal_string')
        return value

    @field_validator('image')
    @classmethod
    def image_reference(cls,value):
        if value is not None and (urlsplit(value).scheme not in {'http','https'} or not urlsplit(value).hostname):
            raise ValueError('image_requires_http_reference')
        return value


class SearchSnapshot(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    appid:StrictStr=Field(min_length=1,max_length=100)
    api:StrictStr=Field(min_length=1,max_length=1000)
    keyword:StrictStr=Field(min_length=1,max_length=200)
    province:StrictStr=Field(min_length=1,max_length=100)
    city:StrictStr=Field(min_length=1,max_length=100)
    latitude:float=Field(ge=-90,le=90,allow_inf_nan=False)
    longitude:float=Field(ge=-180,le=180,allow_inf_nan=False)
    fetched_at:StrictStr
    module_count:StrictInt=Field(ge=0)
    product_count:StrictInt=Field(ge=0,le=5000)
    products:list[SearchProduct]=Field(max_length=5000)

    @field_validator('fetched_at')
    @classmethod
    def timestamp(cls,value):
        if datetime.fromisoformat(value).utcoffset() is None:raise ValueError('fetched_at_requires_timezone')
        return value

    @field_validator('api')
    @classmethod
    def source_path(cls,value):
        if not value.startswith('/') or value.startswith('//') or '?' in value or '#' in value:
            raise ValueError('api_is_a_source_path_not_a_request_url')
        return value

    @model_validator(mode='after')
    def count_matches(self):
        if self.product_count!=len(self.products):raise ValueError('product_count_mismatch')
        return self


def canonical(blob):
    return json.dumps(blob,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def import_snapshot(blob,*,origin='user_import'):
    if origin not in {'user_import','fixture'}:raise ValueError('invalid_snapshot_origin')
    parsed=SearchSnapshot.model_validate(blob)
    # Preserve all supplied fields/strings, including IDs and timestamp offset.
    payload=parsed.model_dump(exclude_unset=True)
    encoded=canonical(payload)
    if len(encoded.encode('utf-8'))>20_000_000:raise ValueError('snapshot_too_large')
    fixture=json.loads((ROOT/'fixtures/source_baijiu_chengdu.json').read_text(encoding='utf-8-sig'))
    if canonical(fixture)==encoded:origin='fixture'
    if any(marker in p.name+p.store for p in parsed.products for marker in ('示例','演示','非真实')):origin='synthetic'
    sha=hashlib.sha256(encoded.encode('utf-8')).hexdigest();key=digest('search-snapshot',sha)
    selected=0;beer_count=0
    with connect() as db:
        changed=db.execute('''INSERT OR IGNORE INTO search_snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
             (key,sha,origin,parsed.appid,parsed.api,parsed.keyword,parsed.province,parsed.city,str(parsed.latitude),
              str(parsed.longitude),parsed.fetched_at,parsed.module_count,parsed.product_count,encoded,now())).rowcount
        for index,p in enumerate(parsed.products):
            beer=classify_beer(p.name);merchant=classify_merchant(p.store)
            beer_count+=int(beer=='beer');selected+=int(beer=='beer' and merchant['include_candidate'])
            db.execute('''INSERT OR IGNORE INTO search_snapshot_products
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'source_unspecified')''',
                 (digest('snapshot-row',key,index),key,index,p.name,p.store,p.spu_id,p.sku_id,p.price,p.original_price,
                  p.sales,p.delivery,p.image,beer,merchant['classification'],int(merchant['include_candidate'])))
    return {'snapshot_id':key,'created':bool(changed),'origin':origin,'received':parsed.product_count,
            'beer_rows':beer_count,'alcohol_specialist_beer_candidates':selected,'qualified_prices_created':0,
            'source_api_callable_verified':False,'city_basis':'source_declared','price_semantics':'source_unspecified'}


def import_snapshot_file(path:Path,*,origin='user_import'):
    if path.stat().st_size>20_000_000:raise ValueError('snapshot_too_large')
    return import_snapshot(json.loads(path.read_text(encoding='utf-8-sig')),origin=origin)
