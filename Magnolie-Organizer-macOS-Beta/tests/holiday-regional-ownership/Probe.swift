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
        let (sn,st)=try await fetch(["DE-SN"])
        check("owned region",st.calls==["/PublicHolidays:DE-SN"] && schools(sn).map{$0.sourceId}==["synthetic-de-sn"] && !coverage(sn))
        let (by,bt)=try await fetch(["DE-BY"])
        check("sibling keeps HTTP",bt.calls==["/PublicHolidays:DE-BY","/SchoolHolidays:DE-BY"] && schools(by).count==2)
        check("exact sibling scope",schools(by).count==2 && schools(by).allSatisfy{$0.regions==["DE-BY"] && !$0.nationwide && $0.sourceId.isEmpty} && !coverage(by) && by.sources.isEmpty)
        let (mix,mt)=try await fetch(["DE-SN","DE-BY"])
        check("mixed regions",mt.calls==["/PublicHolidays:DE-SN","/PublicHolidays:DE-BY","/SchoolHolidays:DE-BY"] && schools(mix).count==3 && !coverage(mix))
        let (nat,nt)=try await fetch([])
        check("national blocked",nt.calls==["/PublicHolidays:"] && schools(nat).isEmpty && nat.sources.map{$0.status}==["unavailable"])
        let (u,ut)=try await fetch(["DE-SN"],year:2027)
        check("unpublished blocked",ut.calls==["/PublicHolidays:DE-SN"] && schools(u).isEmpty && u.sources.map{$0.status}==["unavailable"])
        let (b,bt2)=try await fetch(["DE-SN"],blocked:true)
        check("blocked owner",bt2.calls==["/PublicHolidays:DE-SN"] && schools(b).isEmpty && b.sources.map{$0.status}==["unavailable"])
        let (sib,sibt)=try await fetch(["DE-BY"],blocked:true)
        check("blocked owner sibling",sibt.calls.contains("/SchoolHolidays:DE-BY") && schools(sib).count==2)
        let (o,ot)=try await fetch(["DE-BY"],school:false)
        check("opt-out",ot.calls==["/PublicHolidays:DE-BY"] && o.sources.isEmpty)
        let malformed:[Any]=[NSNull(),[String](),"DE-SN",["DE-SN","DE-SN"],["FR-GP"],[""]]
        for (i,v) in malformed.enumerated(){
            let t=Transport(); var rejected=false
            do {
                let q=try HolidayService.Query(country:"DE",regions:[.init(code:"DE-BY",name:"Bavaria")],years:[2026],includeSchool:true)
                _=try await HolidayService(transport:t,routingJSON:registry(v)).fetchResult(q)
            } catch { rejected=true }
            check("invalid ownership \(i)",rejected && t.calls.isEmpty)
        }
        let t=Transport(); var rejected=false
        do {
            let q=try HolidayService.Query(country:"DE",regions:[.init(code:"DE-BY",name:"Bavaria")],years:[2026],includeSchool:true)
            _=try await HolidayService(transport:t,routingJSON:registry(["DE-SN"],false,true)).fetchResult(q)
        } catch { rejected=true }
        check("foreign profile rejected",rejected && t.calls.isEmpty)
        for (c,region) in [("PL","PL-MZ"),("CZ","CZ-PR-1-5")] {
            let (old,t)=try await fetch([region],year:2029,country:c)
            check("legacy \(c)",t.calls.count==1 && t.calls[0].hasPrefix("/PublicHolidays:") && schools(old).isEmpty && old.sources.map{$0.status}==["unavailable"])
        }
        print("RESULT \(passed)/\(passed+failed)")
        if failed != 0 { exit(1) }
    }
}
