from beer_system.registry_run import fresh_rows, strict_current_prices, discovery_checked_codes


def test_fresh_export_keeps_only_new_observations_across_offsets():
    records = [{'fetched_at':'2026-11-07T09:59:59+08:00','name':'old'},
               {'fetched_at':'2026-11-07T02:00:00+00:00','name':'new'},
               {'fetched_at':'','name':'unknown'}]
    assert fresh_rows(records,'2026-11-07T10:00:00+08:00') == [records[1]]


def test_failed_address_does_not_disappear_from_resume_discovery_queue():
    results=[{'steps':[{'district_code':'a','status':'needs_review'},
                       {'district_code':'b','status':'partial','shop_search':{'evidence_ids':['e']}}]}]
    assert discovery_checked_codes(results)=={'b'}


def test_surprise_price_is_held_even_if_legacy_numeric_rules_pass():
    raw={'observation_id':'o','price':'29.90','original_price':'51.80','price_raw':'surprise 29.9',
         'price_semantics':'surprise_display_unverified','price_status':'observed_price_passed_rules'}
    goods,audit=strict_current_prices([raw],[])
    assert goods[0]['price']=='' and goods[0]['original_price']=='51.80'
    assert goods[0]['price_status']=='excluded_see_price_audit'
    assert audit[0]['price']=='29.90'
    assert raw['price']=='29.90'


def test_csv_checkpoint_separates_history_price_review_and_sampling_district(tmp_path,monkeypatch):
    import beer_system.registry_run as module
    from beer_system.liquor_catalogue import FIELDS
    plan=tmp_path/'plan';plan.mkdir()
    module.write_csv(plan/'county_tasks.csv',[{'district_code':'510104','menu_status':'pending','point_status':'pending'}],
                     ['district_code','menu_status','point_status'])
    target={'city_code':'510100','name_match_key':'某酒行','source_store_name':'某酒行'}
    module.write_csv(plan/'store_targets.csv',[target],list(target))
    module.write_csv(plan/'spec_reference.csv',[],['product_name','upc_raw','unit_volume_ml_raw','pack_count_raw'])
    old={key:'' for key in FIELDS}
    old.update(city_code='510100',store='某酒行',name='旧啤酒',fetched_at='2026-11-07T09:59:59+08:00')
    new={**old,'name':'新啤酒','observation_id':'o','price':'29.9','original_price':'51.8',
         'origin':'live_ui','price_status':'observed_price_passed_rules','price_semantics':'surprise_display_unverified',
         'district_code':'510104','district':'锦江区','fetched_at':'2026-11-07T10:00:01+08:00',
         'source_review_status':'no_block_detected_in_region_captures'}
    def export(directory):
        directory.mkdir()
        foreign={**new,'origin':'fixture','name':'不得混入的样本','observation_id':'fake'}
        for name,items in [('all_platform_beer_observations.csv',[old,new,foreign]),('platform_beer_price_audit.csv',[]),
                           ('beer_identity_review.csv',[]),('beer_mixed_bundle_review.csv',[])]:
            module.write_csv(directory/name,items,FIELDS)
        return {'observations':3}
    monkeypatch.setattr(module,'export_platform_beer',export)
    report=module.snapshot_results(tmp_path,{'run_id':'r','started_at':'2026-11-07T10:00:00+08:00'})
    assert report['new_beer_observations']==1 and report['accepted_price_rows']==0
    data=module.read_csv(tmp_path/'本批次啤酒商品.csv')
    assert len(data)==1 and data[0]['name']=='新啤酒' and data[0]['price']==''
    assert data[0]['district_code']=='' and data[0]['sampling_district_code']=='510104'
    assert module.read_csv(tmp_path/'本批次价格审计.csv')[0]['price']=='29.9'
    assert module.read_csv(tmp_path/'本批次门店全名及待办.csv')[0]['run_status']=='name_candidate_requires_address_review'
