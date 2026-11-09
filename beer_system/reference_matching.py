"""Exact reference candidates; no inferred platform identities or inventory."""
from collections import defaultdict
from .coverage_plan import normalized


def store_name_candidates(targets, observations):
    index = defaultdict(set)
    for item in observations:
        index[(item.get('city_code'), normalized(item.get('store', '')))].add(item.get('store', ''))
    result = []
    for target in targets:
        candidates = index.get((target['city_code'], target['name_match_key']), set())
        result.append({**target, 'observed_store_full_name': ' | '.join(sorted(candidates)),
                       'run_status': 'name_candidate_requires_address_review' if candidates else 'pending_identity',
                       'run_reason': 'exact_city_name_only_not_verified_identity' if candidates else 'registry_identity_resolution_not_completed'})
    return result


def spec_candidates(observations, references):
    index = defaultdict(list)
    for reference in references:
        index[normalized(reference['product_name'])].append(reference)
    results = []
    for item in observations:
        matches = index.get(normalized(item.get('visually_read_name') or item['name']), [])
        volumes = sorted({r['unit_volume_ml_raw'] for r in matches if r['unit_volume_ml_raw']})
        packs = sorted({r['pack_count_raw'] for r in matches if r['pack_count_raw']})
        risky = any(r.get('upc_conflict') or r.get('formula_columns') for r in matches)
        status = ('no_exact_reference' if not matches else 'conflict_or_formula_review' if risky or len(volumes)>1 or len(packs)>1
                  else 'exact_name_reference_only_not_observed_spec')
        results.append({'observation_id': item.get('observation_id', ''), 'store': item.get('store', ''),
                        'product_name': item['name'], 'match_status': status,
                        'reference_upcs': '|'.join(sorted({r['upc_raw'] for r in matches if r['upc_raw']})),
                        'reference_volume_ml': '|'.join(volumes), 'reference_pack_count': '|'.join(packs),
                        'reference_rows': '|'.join(r['sheet']+':'+r['source_row'] for r in matches),
                        'observed_spec_overwritten': False})
    return results
