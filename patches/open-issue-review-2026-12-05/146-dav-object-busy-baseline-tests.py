

def test_busy_generation_before_network_is_distinct(scenario):
    import fcntl
    store, provider, args = scenario
    with open(store.path + '.lock', 'r+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(NextcloudError) as error:
            read_native_dav_object(**args)
        assert error.value.code == 'account_busy'
    assert provider.calls == []
    assert read_native_dav_object(**args).generation == args['generation']


def test_busy_generation_during_report_is_distinct(scenario):
    import fcntl
    store, provider, args = scenario
    with open(store.path + '.lock', 'r+b') as lock:
        def hold(method):
            if method == 'REPORT':
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        provider.on_request = hold
        with pytest.raises(NextcloudError) as error:
            read_native_dav_object(**args)
        assert error.value.code == 'account_busy'
    assert [call[0] for call in provider.calls] == ['PROPFIND', 'REPORT']
    provider.on_request = lambda method: None
    provider.calls.clear()
    assert read_native_dav_object(**args).generation == args['generation']
