package io.gitlab.maik3531.magnolietabletbeta
import org.json.JSONObject
import org.json.JSONArray
import java.net.URLDecoder
import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.nio.file.Path

fun row(codes: List<String> = emptyList(), nationwide:Boolean=false, subdivisions:List<String> = emptyList(), name:String="Break", start:String="2026-12-20",end:String="2027-01-04", rawGroups:Any?=null):JSONObject = JSONObject(mapOf("startDate" to start,"endDate" to end,"name" to name,"nationwide" to nationwide,"groups" to (rawGroups ?: JSONArray(codes.map{JSONObject(mapOf("code" to it))})),"subdivisions" to JSONArray(subdivisions.map{JSONObject(mapOf("code" to it))})))
fun run(country:String, regions:List<String>, school:Boolean=true, years:List<Int> = listOf(2026),
        routingJson:String? = null, rows:(String,Map<String,String>)->List<JSONObject>):Pair<HolidayService.Result,List<Pair<String,Map<String,String>>>> {
    val requests=mutableListOf<Pair<String,Map<String,String>>>()
    val transport=BoundedHttpTransport { request, _ ->
        val endpoint=request.uri.path.substringAfterLast('/')
        val fields=request.uri.rawQuery.split('&').associate { val p=it.split('=',limit=2); URLDecoder.decode(p[0],StandardCharsets.UTF_8) to URLDecoder.decode(p[1],StandardCharsets.UTF_8) }
        requests.add(endpoint to fields)
        Response(200,JSONArray(rows(endpoint,fields)).toString().encodeToByteArray())
    }
    val service = if (routingJson == null) HolidayService(transport) else HolidayService(transport, routingJson)
    return service.fetch(HolidayService.Query(country,regions.map{HolidayService.Region(it,it)},years,school)) to requests
}
fun main(args: Array<String>) {
    var passed=0; var total=0
    fun checkCase(name:String, action:()->Boolean){total++;try{if(action()){passed++;println("PASS $name")}else println("FAIL $name")}catch(e:Exception){println("FAIL $name: ${e.message}")}}
    val byCountry=mapOf("BE" to listOf("BE-DE","BE-FR","BE-NL"),"NL" to listOf("NL-NO","NL-MI","NL-ZU"))
    for((country,codes) in byCountry) {
        for(code in codes) {
            val (result,reqs)=run(country,listOf(code)){endpoint,_-> if(endpoint=="PublicHolidays")listOf(row(nationwide=true))else listOf(row(listOf(code)))}
            checkCase("$code group URL"){reqs.any{it.first=="SchoolHolidays" && it.second["groupCode"]==code && "subdivisionCode" !in it.second}}
            checkCase("$code national public URL"){reqs.count{it.first=="PublicHolidays" && "subdivisionCode" !in it.second && "groupCode" !in it.second}==1}
            checkCase("$code group coverage"){result.coverage.any{it.kind=="school-holiday" && it.region==code}}
            checkCase("$code cross-year inclusive interval"){result.entries.any{it.kind=="school-holiday"&&it.start=="2026-12-20"&&it.end=="2027-01-04"&&it.regions==listOf(code)}}
        }
        val (multi,multiReq)=run(country,codes){endpoint,_->if(endpoint=="PublicHolidays")listOf(row(nationwide=true))else listOf(row(codes))}
        checkCase("$country one public request"){multiReq.count{it.first=="PublicHolidays"}==1}
        checkCase("$country union and label"){multi.entries.single{it.kind=="school-holiday"}.let{it.regions.toSet()==codes.toSet() && it.regionLabel==codes.sorted().joinToString(", ")}}
        val (national,_)=run(country,emptyList()){endpoint,_->if(endpoint=="PublicHolidays")listOf(row(nationwide=true))else codes.map{row(listOf(it))}}
        checkCase("$country all group coverage"){national.coverage.any{it.kind=="school-holiday"&&it.region==""} && national.entries.single{it.kind=="school-holiday"}.regions.toSet()==codes.toSet()}
        for((label,fixture) in listOf("missing" to listOf(row()),"foreign" to listOf(row(listOf("XX-1"))),"wrong" to listOf(row(listOf(codes[1]))),"explicit local" to listOf(row(codes,subdivisions=listOf("$country-X")).put("regionalScope","Local")),"malformed" to listOf(row(rawGroups="bad")),"empty" to emptyList())) {
            val (r,_)=run(country,listOf(codes[0])){endpoint,_->if(endpoint=="PublicHolidays")listOf(row(nationwide=true))else fixture}
            checkCase("$country $label no school coverage"){r.coverage.none{it.kind=="school-holiday"}}
            checkCase("$country $label no invented school entry"){r.entries.none{it.kind=="school-holiday"}}
        }
        val (partial,_)=run(country,emptyList()){endpoint,_->if(endpoint=="PublicHolidays")listOf(row(nationwide=true))else listOf(row(listOf(codes[0])))}
        checkCase("$country partial national no coverage"){partial.coverage.none{it.kind=="school-holiday"} && partial.entries.any{it.kind=="school-holiday"&&it.regions==listOf(codes[0])}}
        val (optOut,optReq)=run(country,codes,false){_,_->listOf(row(nationwide=true))}
        checkCase("$country opt-out single public"){optReq.size==1 && optOut.coverage.single().region==""}
        checkCase("$country mixed query rejected"){try{run(country,listOf(codes[0],"$country-X")){_,_->emptyList()};false}catch(e:HolidayException){e.code=="holiday_invalid_query"}}
    }
    for((country,region,provider) in listOf(Triple("AT","AT-9","AT-WI"),Triple("DE","DE-BY","DE-BY"))) {
        val(r,reqs)=run(country,listOf(region)){_,_->listOf(row(subdivisions=listOf(provider)))}
        checkCase("$country existing subdivision URL"){reqs.size==2&&reqs.all{it.second["subdivisionCode"]==provider&&"groupCode" !in it.second}}
        checkCase("$country existing coverage and ISO"){r.coverage.size==2&&r.entries.all{it.regions==listOf(region)}}
    }
    // #1397: positive official records do not certify school replacement coverage.
    val years = listOf(2026, 2027, 2028)
    fun periods(region: String): List<String> {
        if (region == "PL-MZ") return listOf(
            "2026-01-19|2026-02-01|winter-2026-group-1",
            "2026-04-02|2026-04-07|spring-2025-2026",
            "2026-06-27|2026-08-31|summer-2025-2026",
            "2026-12-23|2026-12-31|christmas-2026-2027",
            "2027-02-01|2027-02-14|winter-2027-group-2",
            "2027-03-25|2027-03-30|spring-2026-2027",
            "2027-06-26|2027-08-31|summer-2026-2027",
            "2028-01-31|2028-02-13|winter-2028-group-2")
        if (region.isEmpty()) return emptyList()
        val first = region == "CZ-PR-1-5"
        return listOf(
            "2026-10-29|2026-10-30|autumn-2026-2027-1",
            "2026-12-23|2027-01-03|christmas-2026-2027",
            "2027-01-29|2027-01-29|half-term-2026-2027",
            if (first) "2027-02-22|2027-02-28|spring-group-d-2026-2027" else "2027-03-01|2027-03-07|spring-group-e-2026-2027",
            "2027-03-25|2027-03-25|easter-2026-2027",
            "2027-07-01|2027-08-31|summer-2026-2027",
            "2027-10-27|2027-10-27|autumn-2027-2028-1",
            "2027-10-29|2027-10-29|autumn-2027-2028-2",
            "2027-12-23|2028-01-02|christmas-2027-2028",
            "2028-02-04|2028-02-04|half-term-2027-2028",
            if (first) "2028-03-06|2028-03-12|spring-group-d-2027-2028" else "2028-03-13|2028-03-19|spring-group-e-2027-2028",
            "2028-04-13|2028-04-13|easter-2027-2028",
            "2028-07-01|2028-09-03|summer-2027-2028")
    }
    for ((country, region) in listOf("PL" to "", "PL" to "PL-MZ", "CZ" to "", "CZ" to "CZ-PR-1-5", "CZ" to "CZ-PR-6-10")) {
        val selected = listOf(region).filter { it.isNotEmpty() }
        val publicCode = if (region.startsWith("CZ-PR-")) "CZ-PR" else selected.singleOrNull()
        val publicRegions = listOfNotNull(publicCode)
        val (result, requests) = run(country, selected, years = years) { endpoint, fields ->
            val date = fields.getValue("validFrom")
            if (endpoint != "PublicHolidays") emptyList() else listOf(row(nationwide = selected.isEmpty(),
                subdivisions = publicRegions, name = "Public", start = date, end = date))
        }
        val label = region.ifEmpty { country }
        checkCase("$label only public HTTP with exact scope") {
            requests.size == years.size && requests.zip(years).all { (request, year) ->
                val (endpoint, fields) = request
                endpoint == "PublicHolidays" && fields["countryIsoCode"] == country && fields["subdivisionCode"] == publicCode &&
                    "groupCode" !in fields && fields["validFrom"] == "$year-01-01" && fields["validTo"] == "$year-12-31"
            }
        }
        checkCase("$label independent public rows and public-only coverage") {
            val holidays = result.entries.filter { it.kind == "public-holiday" }
            holidays.map { it.start } == years.map { "$it-01-01" } && holidays.all {
                it.country == country && it.end == it.start && it.name == "Public" && it.sourceId.isEmpty() &&
                    it.selectedRegions == selected && it.regions == publicRegions && it.nationwide == selected.isEmpty()
            } && result.coverage == years.map { HolidayService.Coverage(country, region, "public-holiday", "$it-01-01", "$it-12-31") }
        }
        val id = if (country == "PL") "pl-men-general" else "cz-msmt-general"
        val scope = if (country == "PL") "general-public-school" else "general-school-calendar"
        val revision = if (country == "PL") "415f6d9db3c61306f0752ccb057d12dcff4b66328ebce165982538adea256dd6"
                       else "311c2e2bd724c7c25d82ba70b0c0ac4be37e9c8d7c88fca3eb42b79ecadb63f1"
        checkCase("$label annual school source states") {
            result.sources == years.map {
                if (region.isEmpty()) HolidayService.SourceState(country, region, "school-holiday", it, "", "", "unavailable", "")
                else HolidayService.SourceState(country, region, "school-holiday", it, id, revision, "verified", scope)
            }
        }
        checkCase("$label exact official school records across years") {
            val school = result.entries.filter { it.kind == "school-holiday" }
            school.map { "${it.start}|${it.end}|${it.sourceRecordId}" } == periods(region) && school.all {
                it.country == country && it.sourceId == id && it.sourceRevision == revision && it.sourceScope == scope &&
                    !it.nationwide && it.selectedRegions == selected && it.regions == selected &&
                    it.organizerValue().getString("sourceRecordId") == it.sourceRecordId
            }
        }
    }
    val (emptyCzech, emptyRequests) = run("CZ", emptyList()) { _, _ -> emptyList() }
    checkCase("Empty Czech public response grants no coverage or school fallback") {
        emptyRequests.map { it.first } == listOf("PublicHolidays") && emptyCzech.entries.isEmpty() &&
            emptyCzech.coverage.isEmpty() && emptyCzech.sources.single().status == "unavailable"
    }
    // Exercise the OpenHolidays guards only with an explicitly unmanaged registry.
    val legacy = """{"schemaVersion":1,"sources":{},"policies":[]}"""
    val (polish, polishRequests) = run("PL", emptyList(), years = years, routingJson = legacy) { _, fields ->
        val date = fields.getValue("validFrom")
        listOf(row(nationwide = true, start = date, end = date))
    }
    checkCase("Unmanaged Poland holds only the known bad school years") {
        polishRequests.filter { it.first == "PublicHolidays" }.map { it.second["validFrom"] } == years.map { "$it-01-01" } &&
        polishRequests.filter { it.first == "SchoolHolidays" }.map { it.second["validFrom"] } == listOf("2028-01-01") &&
            polish.entries.filter { it.kind == "school-holiday" }.map { it.start } == listOf("2028-01-01") &&
            polish.coverage.filter { it.kind == "school-holiday" }.map { it.start } == listOf("2028-01-01") &&
            polish.coverage.filter { it.kind == "public-holiday" }.map { it.start } == listOf("2026-01-01", "2027-01-01", "2028-01-01")
    }
    val (czech, czechRequests) = run("CZ", emptyList(), routingJson = legacy) { endpoint, _ ->
        if (endpoint == "PublicHolidays")
            listOf(row(nationwide = true, name = "National holiday", start = "2026-10-28", end = "2026-10-28"))
        else listOf(
            row(subdivisions = listOf("CZ-PR"), name = "Prague first district", start = "2026-02-23", end = "2026-03-01"),
            row(subdivisions = listOf("CZ-PR"), name = "Prague other district", start = "2026-03-02", end = "2026-03-08"),
            row(nationwide = true, name = "Summer", start = "2026-07-01", end = "2026-08-31")
        )
    }
    checkCase("Czech country uses unfiltered requests") {
        czechRequests.size == 2 && czechRequests.all { "subdivisionCode" !in it.second && "groupCode" !in it.second }
    }
    checkCase("Czech country retains both Prague rows with district scope") {
        czech.entries.count { it.regions == listOf("CZ-PR") && !it.nationwide } == 2
    }
    checkCase("Czech country retains national school and public rows") {
        czech.entries.filter { it.nationwide }.map { it.kind }.toSet() == setOf("school-holiday", "public-holiday")
    }
    checkCase("Czech country certifies only public coverage") { czech.coverage.map { it.kind } == listOf("public-holiday") }
    val (emptyLegacy, legacyRequests) = run("CZ", emptyList(), routingJson = legacy) { _, _ -> emptyList() }
    checkCase("Empty unmanaged Czech responses do not certify coverage") {
        legacyRequests.map { it.first } == listOf("PublicHolidays", "SchoolHolidays") && emptyLegacy.coverage.isEmpty() && emptyLegacy.entries.isEmpty()
    }
    // Refs #857: exact bytes captured from the country and group endpoints.
    val fixtures = Path.of(args.single())
    for ((country,codes) in byCountry) for (selected in listOf("") + codes) {
        val requests = mutableListOf<Pair<String,Map<String,String>>>()
        val service=HolidayService(BoundedHttpTransport { request,_ ->
            val endpoint=request.uri.path.substringAfterLast('/')
            val fields=request.uri.rawQuery.split('&').associate { val p=it.split('=',limit=2); URLDecoder.decode(p[0],StandardCharsets.UTF_8) to URLDecoder.decode(p[1],StandardCharsets.UTF_8) }
            requests.add(endpoint to fields)
            val prefix=if(endpoint=="SchoolHolidays") fields["groupCode"] ?: country else country
            Response(200,Files.readAllBytes(fixtures.resolve("$prefix-$endpoint.json")))
        })
        val result=service.fetch(HolidayService.Query(country,if(selected.isEmpty())emptyList() else listOf(HolidayService.Region(selected,selected)),listOf(2026),true))
        val raw=JSONArray(Files.readString(fixtures.resolve("${selected.ifEmpty{country}}-SchoolHolidays.json")))
        val prefix = selected.ifEmpty { country }
        checkCase("$prefix captured periods, dates, names and groups exact") {
            val count = mapOf("BE" to 16, "BE-DE" to 4, "BE-FR" to 6, "BE-NL" to 6,
                              "NL" to 10, "NL-NO" to 6, "NL-MI" to 6, "NL-ZU" to 6).getValue(prefix)
            val actual = result.entries.filter { it.kind == "school-holiday" }
            if (raw.length() != count || actual.size != count) return@checkCase false
            val remaining = mutableMapOf<String, JSONObject>()
            for (i in 0 until raw.length()) {
                val item = raw.getJSONObject(i)
                val id = item.get("id") as? String ?: return@checkCase false
                if (id.isBlank() || remaining.put(id, item) != null) return@checkCase false
            }
            for (entry in actual) {
                val id = entry.holidayPeriodId
                val item = remaining.remove(id) ?: return@checkCase false
                val names = item.getJSONArray("name")
                val name = (0 until names.length()).map { names.getJSONObject(it) }
                    .single { it.getString("language") == "EN" }.getString("text")
                val groups = item.getJSONArray("groups")
                val codes = (0 until groups.length()).map { groups.getJSONObject(it).getString("code") }.sorted()
                if (entry.organizerValue().get("ferienPeriodenId") != id || entry.name != name ||
                    entry.start != item.getString("startDate") || entry.end != item.getString("endDate") ||
                    entry.regions != codes) return@checkCase false
            }
            remaining.isEmpty()
        }
        checkCase("${selected.ifEmpty{country}} captured group coverage") {result.coverage.filter{it.kind=="school-holiday"}.map{it.region}==listOf(selected)}
        checkCase("${selected.ifEmpty{country}} captured public scope") {result.coverage.any{it.kind=="public-holiday"&&it.region==""} && requests.filter{it.first=="PublicHolidays"}.all{"groupCode" !in it.second && "subdivisionCode" !in it.second}}
    }
    for((country,codes) in byCountry) {
        val code=codes[0]
        fun one(fixture:JSONObject, selected:Boolean=true): HolidayService.Result = run(country,if(selected)listOf(code) else emptyList()){endpoint,_->if(endpoint=="PublicHolidays")listOf(row(nationwide=true))else listOf(fixture)}.first
        val expanded=row(listOf(code),subdivisions=listOf("$country-MUNICIPAL"))
        val result=one(expanded)
        checkCase("$country expanded groups keep only group identity") {result.entries.single{it.kind=="school-holiday"}.regions==listOf(code) && result.coverage.any{it.kind=="school-holiday"&&it.region==code}}
        val exception=one(row(listOf(code),subdivisions=listOf("$country-MUNICIPAL")).put("tags",JSONArray(listOf("Exception"))))
        checkCase("$country Exception tag alone preserves group") {exception.entries.single{it.kind=="school-holiday"}.regions==listOf(code) && exception.coverage.any{it.kind=="school-holiday"}}
        val national=one(row(codes,nationwide=true,subdivisions=listOf("$country-MUNICIPAL")))
        checkCase("$country all groups nationwide expansion consistent") {national.entries.single{it.kind=="school-holiday"}.regions.toSet()==codes.toSet() && national.coverage.any{it.kind=="school-holiday"}}
        val local=one(row(listOf(code),subdivisions=listOf("$country-MUNICIPAL")).put("regionalScope","Local"),false)
        checkCase("$country explicit Local country retained locally") {local.entries.single{it.kind=="school-holiday"}.regions==listOf("$country-MUNICIPAL") && local.coverage.none{it.kind=="school-holiday"}}
        val subdivisionOnly=one(row(subdivisions=listOf("$country-MUNICIPAL")),false)
        checkCase("$country subdivision-only country retained locally") {subdivisionOnly.entries.single{it.kind=="school-holiday"}.regions==listOf("$country-MUNICIPAL") && subdivisionOnly.coverage.none{it.kind=="school-holiday"}}
        for (invalid in listOf("Unknown",42,JSONObject.NULL)) {
            val r=one(row(listOf(code)).put("regionalScope",invalid))
            checkCase("$country invalid regionalScope $invalid grants no coverage") {r.entries.single{it.kind=="school-holiday"}.regions==listOf(code) && r.coverage.none{it.kind=="school-holiday"}}
        }
        for((label,bad) in listOf("foreign subdivision" to row(listOf(code),subdivisions=listOf("XX-FOREIGN")),"prefixless subdivision" to row(listOf(code),subdivisions=listOf("MUNICIPAL")),"malformed subdivisions" to row(listOf(code)).put("subdivisions","invalid"),"local without local identity" to row(listOf(code)).put("regionalScope","Local"))) {
            checkCase("$country $label rejected") {
                try {val r=one(bad);r.entries.none{it.kind=="school-holiday"} && r.coverage.none{it.kind=="school-holiday"}} catch(e:HolidayException){e.code=="holiday_invalid_response"}
            }
        }
    }
    println("$passed/$total"); if(passed!=total) kotlin.system.exitProcess(1)
}
