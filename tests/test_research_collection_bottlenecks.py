from scripts.research_collection_bottlenecks import stats


def test_offline_metrics_empty_single_and_nearest_rank_p95():
    assert stats([])=={'n':0}
    assert stats([3])=={'n':1,'p50':3,'p95':3,'min':3,'max':3}
    result=stats(list(range(1,21)))
    assert result['p50']==10.5 and result['p95']==19
