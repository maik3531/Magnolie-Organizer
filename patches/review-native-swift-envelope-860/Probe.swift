import Foundation
final class Transport: BoundedHTTPTransport {
    var calls: [String] = []
    func send(_ req: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        let region = URLComponents(url:req.url,resolvingAgainstBaseURL:false)!.queryItems!.first{$0.name == "subdivisionCode"}?.value ?? ""
        calls.append(req.url.path + ":" + region)
        func row(_ n:String,_ code:String,_ y:Int = 2026,_ national:Bool = false) -> [String:Any] {
            ["startDate":"\(y)-03-01","endDate":"\(y)-03-02","name":n,"type":"School","temporalScope":"FullDay","nationwide":national,"subdivisions":code.isEmpty ? [] : [["code":code]]]
        }
        let rows = req.url.path == "/SchoolHolidays" ? [row("right","DE-BY"),row("wrong","DE-SN"),row("wrong year","DE-BY",2029),row("national","",2026,true),row("unknown","")] : []
        return BoundedHTTPResponse(status:200,body:try JSONSerialization.data(withJSONObject:rows))
    }
}
@main struct Probe {
    static func main() async throws {
        var passed=0, failed=0
        func check(_ label:String,_ ok:Bool) {
            print("\(ok ? "PASS" : "FAIL") \(label)")
            if ok { passed += 1 } else { failed += 1 }
        }
        func registry(_ owned:Any, _ blocked:Bool = false, _ foreign:Bool = false) throws -> String {
            var root = try JSONSerialization.jsonObject(with:Data(OfficialHolidayCatalogData.routingJson.utf8)) as! [String:Any]
            var sources=root["sources"] as! [String:Any], policies=root["policies"] as! [[String:Any]]
            let row:[String:Any]=["country":"DE","art":"school-holiday","von":"2026-02-01","bis":"2026-02-02","name":"Synthetic","comment":"","providerType":"School","temporalScope":"FullDay","nationwide":false,"regions":["DE-SN"],"sourceRecordId":"synthetic-1"]
            let cal:[String:Any]=["regions":["DE-SN"],"publicYears":[Int](),"schoolYears":[2026],"publicCoverage":[String:[Int]](),"schoolCoverage":[String:[Int]](),"entries":[row]]
            sources["synthetic-de-sn"]=["provider":"official-catalog","country":"DE","art":"school-holiday","status":blocked ? "blocked":"verified","revision":String(repeating:"a",count:64),"scope":"synthetic-only","reviewedOn":"2026-12-01","requiresRegion":true,"regions":foreign ? ["DE-BY"]:["DE-SN"],"years":[2026],"calendar":cal] as [String:Any]
            policies.append(["country":"DE","art":"school-holiday","sources":["synthetic-de-sn"],"managedRegions":owned])
            root["sources"]=sources; root["policies"]=policies
            return String(data:try JSONSerialization.data(withJSONObject:root),encoding:.utf8)!
        }
        func fetch(_ codes:[String], year:Int=2026, school:Bool=true, blocked:Bool=false,country:String="DE") async throws -> (HolidayService.Result,Transport) {
            let t=Transport()
            let q=try HolidayService.Query(country:country,regions:codes.map{.init(code:$0,name:$0)},years:[year],includeSchool:school)
            return (try await HolidayService(transport:t,routingJSON:registry(["DE-SN"],blocked)).fetchResult(q),t)
        }
        func schools(_ r:HolidayService.Result)->[HolidayService.Entry]{r.entries.filter{$0.kind=="school-holiday"}}
        func coverage(_ r:HolidayService.Result)->Bool{r.coverage.contains{$0.kind=="school-holiday"}}
        // Exact successful response assignment and request ID append extracted
        // from the real host at build time (not an independent serializer).
        func envelope(_ result: HolidayService.Result, _ query: HolidayService.Query, _ holidayRequestID: String?) throws -> [String:Any] {
            var response: [String:Any]
            let holidayMessage = "Test report"
            // HOST_ENVELOPE_ASSIGNMENT
            return try JSONSerialization.jsonObject(with: JSONSerialization.data(withJSONObject: response)) as! [String:Any]
        }
        let cases: [(String,[String],Int,Bool)] = [
            ("owner",["DE-SN"],2026,false),("sibling",["DE-BY"],2026,false),
            ("mixed",["DE-SN","DE-BY"],2026,false),("blocked",["DE-SN","DE-BY"],2026,true),
            ("unpublished",["DE-SN"],2027,false),("national",[],2026,false)
        ]
        for (label,codes,year,blocked) in cases {
            let (result,transport)=try await fetch(codes,year:year,blocked:blocked)
            let query=try HolidayService.Query(country:"DE",regions:codes.map{.init(code:$0,name:$0)},years:[year],includeSchool:true)
            let id="review-860-\(label)"
            let value=try envelope(result,query,id)
            let rows=value["feiertage"] as? [[String:Any]] ?? []
            let receipts=value["quellen"] as? [[String:Any]] ?? []
            let ranges=value["abrufbereiche"] as? [[String:Any]] ?? []
            let school=rows.filter{($0["art"] as? String)=="school-holiday"}
            let owner=school.filter{($0["sourceId"] as? String)=="synthetic-de-sn"}
            let sibling=school.filter{($0["region"] as? String)=="DE-BY"}
            check(label+" envelope keys",Set(value.keys)==Set(["feiertage","jahre","abrufbereiche","quellen","bericht","requestId"]))
            check(label+" correlation",value["requestId"] as? String==id && value["jahre"] as? [Int]==[year])
            check(label+" no school replacement authority",!ranges.contains{($0["art"] as? String)=="school-holiday"})
            let expectedOwner=(label=="owner" || label=="mixed") ? 1:0
            let expectedSibling=(label=="sibling" || label=="mixed" || label=="blocked") ? 2:0
            check(label+" exact school count",school.count==expectedOwner+expectedSibling && owner.count==expectedOwner && sibling.count==expectedSibling)
            check(label+" owner identity",owner.allSatisfy{($0["regions"] as? [String])==["DE-SN"] && ($0["region"] as? String)=="DE-SN" && ($0["sourceRevision"] as? String)==String(repeating:"a",count:64) && ($0["sourceRecordId"] as? String)=="synthetic-1" && ($0["sourceScope"] as? String)=="synthetic-only"})
            check(label+" sibling identity",sibling.allSatisfy{($0["regions"] as? [String])==["DE-BY"] && ($0["nationwide"] as? Bool)==false && $0["sourceId"]==nil && $0["sourceRevision"]==nil})
            if label=="sibling" {
                check(label+" no fabricated receipt",receipts.isEmpty)
            } else {
                let expectedStatus=expectedOwner==1 ? "verified":"unavailable"
                check(label+" receipt status and scope",receipts.count==1 && receipts.first?["status"] as? String==expectedStatus && receipts.first?["year"] as? Int==year && receipts.first?["region"] as? String==(label=="national" ? "":"DE-SN"))
                if expectedOwner==1 { check(label+" receipt revision",receipts.first?["sourceRevision"] as? String==String(repeating:"a",count:64) && receipts.first?["sourceId"] as? String=="synthetic-de-sn") }
            }
            check(label+" no HTTP owner school",!transport.calls.contains("/SchoolHolidays:DE-SN"))
            let noID=try envelope(result,query,nil)
            check(label+" absent ID stays absent",noID["requestId"]==nil)
            let serialized=try JSONSerialization.data(withJSONObject:value,options:[.sortedKeys])
            print("ENVELOPE \(label) \(String(data:serialized,encoding:.utf8)!)")
        }
        print("RESULT \(passed)/\(passed+failed)")
        if failed != 0 { exit(1) }
    }
}
