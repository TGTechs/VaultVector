from vaultvector.models.validation import walk_forward_splits


def test_no_leakage_between_train_and_test():
    for tr, te in walk_forward_splits(n=1000, n_splits=5, min_train=400, gap=10):
        assert tr.max() + 10 < te.min()
        assert set(tr).isdisjoint(te)
