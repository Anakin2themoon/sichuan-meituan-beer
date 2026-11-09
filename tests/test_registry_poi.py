from beer_system.registry_poi import classify_poi_matches
from beer_system.location_navigation import Candidate


def test_exact_public_name_requires_city_and_address_and_is_not_store_identity():
    target={'city_code':'510100','name_match_key':'某酒行(东店)'}
    candidates=[Candidate('a','某酒行（东店）','510100','510104','成都市锦江区甲路1号'),
                Candidate('b','某酒行（东店）','510300','510302','自贡市自流井区甲路1号')]
    status,matches=classify_poi_matches(target,candidates)
    assert status=='exact_public_poi_candidate_not_store_verified'
    assert [c.key for c in matches]==['a']
    assert classify_poi_matches(target,candidates[1:])[0]=='no_exact_match_in_visible_public_pois'


def test_same_name_different_addresses_are_not_resolved_by_first_result():
    target={'city_code':'510100','name_match_key':'某酒行'}
    candidates=[Candidate('a','某酒行','510100','510104','成都市锦江区甲路1号'),
                Candidate('b','某酒行','510100','510105','成都市青羊区乙路2号')]
    status,matches=classify_poi_matches(target,candidates)
    assert status=='ambiguous_public_poi_candidates' and len(matches)==2
