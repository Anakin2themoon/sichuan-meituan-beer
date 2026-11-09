from beer_system.reference_matching import store_name_candidates, spec_candidates


def test_same_name_in_another_city_is_not_a_store_match():
    targets=[{'city_code':'510100','name_match_key':'某酒行','source_store_name':'某酒行','platform_shop_id':''}]
    observations=[{'city_code':'510400','store':'某酒行'}]
    assert store_name_candidates(targets,observations)[0]['run_status']=='pending_identity'
    observations[0]['city_code']='510100'
    result=store_name_candidates(targets,observations)[0]
    assert result['observed_store_full_name']=='某酒行'
    assert result['platform_shop_id']==''
    assert result['run_status']=='name_candidate_requires_address_review'


def test_reference_conflict_is_not_written_as_an_observed_variant():
    observed=[{'name':'某啤酒 500ml','store':'某酒行','observation_id':'o'}]
    refs=[{'product_name':'某啤酒500ml','unit_volume_ml_raw':'500','pack_count_raw':'6',
           'upc_raw':'001','sheet':'Sheet1','source_row':'2','formula_columns':'','upc_conflict':'review'}]
    result=spec_candidates(observed,refs)[0]
    assert result['match_status']=='conflict_or_formula_review'
    assert result['reference_upcs']=='001'
    assert not result['observed_spec_overwritten']
    assert 'volume_ml' not in observed[0]
