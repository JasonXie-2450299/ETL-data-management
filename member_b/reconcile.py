"""Check the supplied release metadata against B's source audit. Does not claim an import."""
from common import A,B,read,save,check
from source_check import sha


def run():
    source = read(B/'results/upstream.json')
    packages = read(A/'deliverables/release_verification.json')['packages']
    rows = []
    for pkg in packages:
        edition = pkg['edition']
        path = A/'results/manifests'/edition/'manifest.json'
        check(sha(path)==pkg['manifest_sha256'],edition)
        m = read(path)
        check(m['sources']['MoviesDW_Full/manifest.json']['sha256']==source['manifest_sha256'],'Source version')
        q = m['quality']
        review = q['reviews']
        n = sum(v['rows'] for k,v in m['files'].items() if k.startswith('reviews/'))
        check(n==pkg['reviews']==review['review_rows']==review['unique_logical_ids']==review['unique_source_ids'],edition)
        audit = q['audit']
        totals = {k:sum(int(x[k]) for x in audit) for k in ('product_count','raw_reviews','valid_reviews','dedup_reviews','quarantine_reviews')}
        movie = next(x for x in audit if x['category']=='movie')
        # Q11 always reports the per-ASIN audit, before v2 work-level deduplication.
        asin_reviews = int(movie['dedup_reviews'])
        if edition=='v2':
            check(asin_reviews==review['source_rows']==n+review['removed_observations'],'Cross-ASIN count')
        else:
            check(asin_reviews==n,'ASIN review count')
        check(int(movie['product_count'])==q['products'],'Movie count')
        check(all(int(x['raw_reviews'])==int(x['valid_reviews'])+int(x['quarantine_reviews']) for x in audit),'Audit')
        if edition in ('v1','v2'):
            check((totals['product_count'],totals['valid_reviews'],totals['dedup_reviews'])==
                  (source['asins_checked'],source['valid'],source['dedup']),'Source totals')
        reference = read(A/'results/opengauss'/edition/'reference_results.json')
        hp = review['potter_reviews'] if edition=='v2' else 8285
        check(sum(x['review_count'] for x in reference['Q12'])==hp,'HP count')
        check(sum(x['product_count'] for x in reference['Q11'])==totals['product_count'],'Q11 count')
        check(sum(x['dedup_reviews'] for x in reference['Q11'])==totals['dedup_reviews'],'Q11 review count')
        rows.append(dict(edition=edition,manifest_sha256=pkg['manifest_sha256'],scope=totals,
            movie_valid=int(movie['valid_reviews']),movie_duplicate_excess=int(movie['valid_reviews'])-asin_reviews,
            **({'cross_asin_removed':asin_reviews-n} if edition=='v2' else {}),
            logical_reviews=n, movies=q['works'],unreviewed=q['works']-review['works_with_reviews'],
            unreviewed_products=q['products']-review['products_with_reviews'],
            review_shards=len(review['by_part']), q02_2010=sum(x['review_count'] for x in reference['Q02']),
            q07_2011=sum(x['review_count'] for x in reference['Q07'])))
    save(B/'results/reconciliation.json',dict(basis='A manifests and reference results only, no B import',
                                            upstream_sha256=source['manifest_sha256'],editions=rows))
    print('Release metadata reconciled')


if __name__=='__main__':
    run()
