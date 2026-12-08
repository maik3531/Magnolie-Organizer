"""#440: marked calendar anniversaries must never silently disappear on success."""
import copy

import pytest

from test_nextcloud import m,nc,SyncDav,run_sync,empty_data,event_ics,task_ics


def marked(uid='fixture-anniversary', date='2000-02-03'):
    return m.ics_schreiben_jahrestage([dict(uid=uid,name='Fixture Anniversary',datum=date,typ='birthday',geaendert=1)])


def mixed_resource():
    def blocks(text):
        lines=m._entfalte_zeilen(text)
        return '\r\n'.join(lines[lines.index('BEGIN:VEVENT'):] if 'BEGIN:VEVENT' in lines else lines[lines.index('BEGIN:VTODO'):]).rsplit('END:VCALENDAR',1)[0]
    return 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'+blocks(marked())+blocks(event_ics())+blocks(task_ics('task','Task'))+'END:VCALENDAR\r\n'


@pytest.mark.parametrize('text',[marked(),mixed_resource(),marked(date='2000-02-29'),marked(date='--02-03')],
                         ids=['marked','mixed','leapday','yearless'])
def test_marked_anniversary_is_imported_or_explicitly_blocked_before_any_sync_commit(monkeypatch,text):
    assert len(m.ics_lesen(text)['jahrestage'])==1
    dav=SyncDav({'calendar':[dict(href='https://cloud.example/calendar/marked.ics',etag='"fixture"',data=text)],'addressbook':[]})
    data=empty_data();data['jahrestage']=[dict(uid='local',name='Keep local',datum='1990-01-02',typ='birthday')]
    before=copy.deepcopy(data)
    try:
        result=run_sync(monkeypatch,dav,data).payload
    except nc.NextcloudError as error:
        assert error.code=='calendar_anniversaries_unsupported'
        assert dav.puts==[] and dav.deletes==[] and data==before
    else:
        assert {item['uid'] for item in result['jahrestage']}=={'local','fixture-anniversary'}, 'Sync silently skipped a parsed marked anniversary'


def test_all_selected_calendars_are_preflighted_before_an_earlier_calendar_can_write(monkeypatch):
    class MultipleDav(SyncDav):
        def collections(self,kind):
            if kind!='calendar':return []
            return [dict(uid=nc.source_id(kind,'https://cloud.example/'+name+'/'),name=name,
                         href='https://cloud.example/'+name+'/',art=kind,supportsVtodo=False) for name in ('first','second')]
        def report(self,href,kind):
            if '/first/' in href:return []
            return [dict(href=href+'marked.ics',etag='"fixture"',data=marked())]
    dav=MultipleDav({'calendar':[],'addressbook':[]});calendars=dav.collections('calendar')
    data=empty_data();first=calendars[0]['uid']
    data['termine']=[dict(uid='local-new',titel='Keep pending upload',datum='2026-11-08',zeit='09:00',geaendert=2,syncKalenderUid=first)]
    data['syncMetadaten']['nextcloud']['kalender'][first]=dict(initialisiert=True,letzterSync=1,etags={})
    before=copy.deepcopy(data)
    with pytest.raises(nc.NextcloudError) as failed:
        run_sync(monkeypatch,dav,data,calendar_ids=[item['uid'] for item in calendars])
    assert failed.value.code=='calendar_anniversaries_unsupported'
    assert data==before and not dav.puts and not dav.deletes


def test_normal_yearly_event_is_not_reclassified_and_unbound_local_anniversary_survives(monkeypatch):
    dav=SyncDav({'calendar':[dict(href='https://cloud.example/calendar/yearly.ics',etag='"fixture"',
        data=event_ics(rrule='RRULE:FREQ=YEARLY\r\n'))],'addressbook':[]})
    data=empty_data();data['jahrestage']=[dict(uid='local',name='Keep local',datum='--02-03',typ='birthday')]
    original=copy.deepcopy(data['jahrestage'])
    first=run_sync(monkeypatch,dav,data).payload
    assert len(first['termine'])==1 and first['jahrestage']==original
    second=run_sync(monkeypatch,dav,first).payload
    assert len(second['termine'])==1 and second['jahrestage']==original
    assert not dav.puts and not dav.deletes


def test_native_error_explains_unsupported_scope_without_claiming_success():
    message=m.nextcloud_fehlertext(nc.NextcloudError('synthetic','calendar_anniversaries_unsupported'))
    assert 'marked anniversaries' in message and 'blocked' in message and 'no complete synchronization' in message

@pytest.mark.parametrize("marker,expected_type", [
    ("X-MAGNOLIE-TYP:Hochzeitstag", "wedding-anniversary"),
    ("X-MAGNOLIE-TYPE-ID:work-anniversary", "work-anniversary"),
    ("X-MAGNOLIE-TYP:Todestag", "death-anniversary"),
    ("X-MAGNOLIE-TYP:legacy-custom", "legacy-custom"),
    ("X-MAGNOLIE-TYP:Sonstiges", "other"),
])
@pytest.mark.parametrize("mixed", [False, True])
def test_legacy_non_birthday_anniversary_preflights_all_calendars(monkeypatch, marker, expected_type, mixed):
    raw = event_ics(uid="legacy-anniversary", rrule="RRULE:FREQ=YEARLY\r\n")
    raw = raw.replace("SUMMARY:", marker + "\r\nSUMMARY:", 1)
    if mixed:
        # Keep normal appointment and task siblings in the same DAV resource.
        def component(ical, kind):
            start = ical.index("BEGIN:" + kind)
            end = ical.index("END:" + kind, start) + len("END:" + kind)
            return ical[start:end] + "\r\n"
        raw = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + component(raw, "VEVENT")
               + component(event_ics(), "VEVENT") + component(task_ics("task", "Task"), "VTODO")
               + "END:VCALENDAR\r\n")
    parsed = m.ics_lesen(raw)
    assert [item["typ"] for item in parsed["jahrestage"]] == [expected_type]
    assert len(parsed["termine"]) == int(mixed)
    assert len(parsed["aufgaben"]) == int(mixed)

    class MultipleDav(SyncDav):
        def collections(self, kind):
            if kind != "calendar":
                return []
            return [dict(uid=nc.source_id(kind, "https://cloud.example/" + name + "/"),
                         name=name, href="https://cloud.example/" + name + "/",
                         art=kind, supportsVtodo=True) for name in ("first", "second")]

        def report(self, href, kind):
            if "/first/" in href:
                return []
            return [dict(href=href + "legacy.ics", etag='"fixture"', data=raw)]

    dav = MultipleDav({"calendar": [], "addressbook": []})
    calendars = dav.collections("calendar")
    first = calendars[0]["uid"]
    data = empty_data()
    data["termine"] = [dict(uid="pending", titel="Keep pending upload", datum="2026-11-08",
                           zeit="09:00", geaendert=2, syncKalenderUid=first)]
    data["jahrestage"] = [dict(uid="local", name="Keep local", datum="1990-01-02", typ="birthday")]
    data["syncMetadaten"]["nextcloud"]["kalender"][first] = dict(initialisiert=True, letzterSync=1, etags={})
    before = copy.deepcopy(data)
    with pytest.raises(nc.NextcloudError) as failed:
        run_sync(monkeypatch, dav, data, calendar_ids=[item["uid"] for item in calendars])
    assert failed.value.code == "calendar_anniversaries_unsupported"
    assert data == before and not dav.puts and not dav.deletes

@pytest.mark.parametrize("local_kind", ["empty", "standalone", "same_uid_standalone"])
def test_legacy_birthday_without_local_contact_binding_is_not_silently_skipped(monkeypatch, local_kind):
    raw = event_ics(uid="legacy-birthday", rrule="RRULE:FREQ=YEARLY\r\n")
    raw = raw.replace("SUMMARY:", "X-MAGNOLIE-TYP:Geburtstag\r\nX-MAGNOLIE-TYPE-ID:birthday\r\nSUMMARY:", 1)
    parsed = m.ics_lesen(raw)
    assert not parsed["termine"] and len(parsed["jahrestage"]) == 1
    assert parsed["jahrestage"][0]["typ"] == "birthday"
    assert parsed["jahrestage"][0]["uid"] == "legacy-birthday"
    dav = SyncDav({"calendar": [dict(href="https://cloud.example/calendar/legacy.ics",
                                      etag='"fixture"', data=raw)], "addressbook": []})
    data = empty_data()
    if local_kind != "empty":
        data["jahrestage"] = [dict(uid="legacy-birthday" if local_kind == "same_uid_standalone" else "local",
                                  name="Remote", datum="2026-08-13", typ="birthday")]
    before = copy.deepcopy(data)
    with pytest.raises(nc.NextcloudError) as failed:
        run_sync(monkeypatch, dav, data)
    assert failed.value.code == "calendar_anniversaries_unsupported"
    assert data == before and not dav.puts and not dav.deletes


def test_unbound_legacy_birthday_in_second_calendar_blocks_before_first_calendar_write(monkeypatch):
    raw = event_ics(uid="legacy-birthday", rrule="RRULE:FREQ=YEARLY\r\n")
    raw = raw.replace("SUMMARY:", "X-MAGNOLIE-TYP:Geburtstag\r\nX-MAGNOLIE-TYPE-ID:birthday\r\nSUMMARY:", 1)
    assert len(m.ics_lesen(raw)["jahrestage"]) == 1

    class MultipleDav(SyncDav):
        def collections(self, kind):
            if kind != "calendar":
                return []
            return [dict(uid=nc.source_id(kind, "https://cloud.example/" + name + "/"),
                         name=name, href="https://cloud.example/" + name + "/",
                         art=kind, supportsVtodo=False) for name in ("first", "second")]

        def report(self, href, kind):
            if "/first/" in href:
                return []
            return [dict(href=href + "legacy.ics", etag='"fixture"', data=raw)]

    dav = MultipleDav({"calendar": [], "addressbook": []})
    calendars = dav.collections("calendar")
    first = calendars[0]["uid"]
    data = empty_data()
    data["termine"] = [dict(uid="pending", titel="Keep pending upload", datum="2026-11-08",
                           zeit="09:00", geaendert=2, syncKalenderUid=first)]
    data["syncMetadaten"]["nextcloud"]["kalender"][first] = dict(initialisiert=True, letzterSync=1, etags={})
    before = copy.deepcopy(data)
    with pytest.raises(nc.NextcloudError) as failed:
        run_sync(monkeypatch, dav, data, calendar_ids=[item["uid"] for item in calendars])
    assert failed.value.code == "calendar_anniversaries_unsupported"
    assert data == before and not dav.puts and not dav.deletes
