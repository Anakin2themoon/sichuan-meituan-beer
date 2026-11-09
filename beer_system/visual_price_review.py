"""Apply explicit evidence-bound visual review; never propagate to other views."""
from .evidence import read_capture
from .normalizer import money
from .price_quality import screen_price
from .settings import ROOT


def apply_reviews(observed, audit, reviews):
    raw_by_id = {row.get('observation_id'): row for row in audit}
    reviews_by_id = {r.get('observation_id'): r for r in reviews}
    for row in observed:
        review = reviews_by_id.get(row.get('observation_id'))
        if not review:
            continue
        raw = raw_by_id.get(row.get('observation_id'))
        if (not raw or review.get('decision') != 'ordinary_display_verified'
            or review.get('pack_total_verified') is not True
            or review.get('raw_product_name') != raw.get('name')
            or review.get('store') != raw.get('store')
            or review.get('evidence_id') != raw.get('evidence_id')):
            raise ValueError('visual_price_review_identity_mismatch')
        evidence_id = review['evidence_id']
        if not evidence_id.isalnum():
            raise ValueError('invalid_visual_review_evidence_id')
        _, metadata = read_capture(ROOT / 'data/captures' / (evidence_id + '.xml'))
        if (metadata['sha256'] != review.get('xml_sha256')
            or metadata['screenshot_sha256'] != review.get('screenshot_sha256')):
            raise ValueError('visual_price_review_capture_changed')
        current, original = money(review.get('price')), money(review.get('original_price'))
        same_single = (review.get('original_price_basis') == 'same_single_unconditional_display'
                       and money(raw.get('original_price')) in {None, current} and original == current)
        if (current is None or original is None or current != money(raw.get('price'))
            or (original != money(raw.get('original_price')) and not same_single)):
            raise ValueError('visual_price_review_amount_mismatch')
        quality = screen_price(current, original, 'visually_verified_unconditional_display',
                               raw.get('price_raw'), raw.get('name'))
        if not quality['include']:
            raise ValueError('visual_price_review_rejected_by_business_rules')
        row.update(price=current, original_price=original, price_raw=raw.get('price_raw'),
                   price_semantics='visually_verified_unconditional_display',
                   price_status='observed_price_passed_rules', rejection_reasons='',
                   visual_review_evidence=evidence_id,
                   original_price_basis='same_single_unconditional_display' if same_single else 'visually_observed_original_price',
                   visually_read_name=review.get('visually_read_name', ''),
                   visual_review_note=review.get('note', ''))
        raw['visual_review_evidence'] = evidence_id
        raw['visual_review_note'] = review.get('note', '')
    return observed, audit
