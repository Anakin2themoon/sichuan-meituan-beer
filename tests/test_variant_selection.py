from pathlib import Path
import pytest
from beer_system.settings import ROOT
from beer_system.retail_observations import parse_retail_variants
from beer_system.variant_selection import option_visual_states


@pytest.mark.parametrize('capture,expected',[
    ('7dd44f6cbb3b432c987594b9ce7a8293',{'常温':True,'冰镇':False}),
    ('520bd79f18254a408ee5deb30d64a529',{'常温':False,'冰镇':False}),
    ('872f7c0a29994b5d8c2ad3d35a3c04c3',{'常温':False,'冰镇':True}),
])
def test_observed_option_selection_states(capture,expected):
    p=ROOT/'data/captures'/(capture+'.xml')
    if not p.exists():pytest.skip('local evidence not packaged')
    xml=p.read_text(encoding='utf-8');groups=parse_retail_variants(xml)['groups']
    states=option_visual_states(xml,p.with_suffix('.png'),groups)
    assert {k:v['selected'] for k,v in states['温度'].items()}==expected
