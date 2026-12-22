function probe(source) {
  function one(start,end) {
    const i=source.indexOf(start); if(i<0||source.indexOf(start,i+1)>=0)throw Error("nonunique "+start);
    const j=source.indexOf(end,i+start.length); if(j<0)throw Error("missing "+end);
    return source.slice(i,j);
  }
  function fn(name) {
    const start="  function "+name+"(";
    const i=source.indexOf(start); if(i<0||source.indexOf(start,i+1)>=0)throw Error(name);
    const line=source.slice(i,source.indexOf("\n",i));
    if(line.endsWith(" }"))return line;
    const j=source.indexOf("\n  }",i); if(j<0)throw Error(name);
    return source.slice(i,j+4);
  }
  const jt=one("  const JT_TYPEN = [","\n  ];")+"\n  ];";
  const helpers=["kopie","pad2","isoVon","ausISO","gueltigesISO","gueltigesTeildatum","gueltigesJahresdatum","kanonischerText","jahrestagTypId","jahrestagsArt","istGeburtstagTyp"].map(fn).join("\n");
  const selection=one("    const vorhandeneEreignisse = eigenesProfil","    const ereignisKasten =");
  const save=one("        data.profilJahrestage = ereignisse.filter","        wendeEigenprofilDatenAn(data);");
  const run=new Function("k","eigenesProfil","DATEN","remove", "const msgid=x=>x,_=x=>x;\n"+jt+"\nconst JT_TYPEN_NACH_ID=new Map(JT_TYPEN.map(t=>[t[0],t]));\n"+helpers+"\n"+selection+"\nconst data={}; if(remove){for(let i=ereignisse.length-1;i>=0;i--)if(istGeburtstagTyp(ereignisse[i].typ))ereignisse.splice(i,1);}\n"+save+"\nreturn {data,rows:ereignisse};");
  const wedding={id:"wedding-fixture",typ:"wedding-anniversary",datum:"2010-06-07",jahrUnbekannt:false};
  const b={id:"typed-birthday",typ:"Geburtstag",datum:"1979-03-04",jahrUnbekannt:false};
  const cases=[
    ["legacy-full",{geburtstag:"1980-04-05",profilJahrestage:[wedding]},"1980-04-05",false,true],
    ["legacy-partial",{geburtstag:"--02-29",profilJahrestage:[wedding]},"--02-29",false,true],
    ["typed-authority",{geburtstag:"1990-01-02",profilJahrestage:[wedding,b]},"1979-03-04",false,true],
    ["invalid-scalar",{geburtstag:"2023-02-29",profilJahrestage:[wedding]},"",false,true],
    ["no-scalar",{profilJahrestage:[wedding]},"",false,true],
    ["no-list",{geburtstag:"1980-04-05"},"1980-04-05",false,false],
    ["empty-list",{geburtstag:"1980-04-05",profilJahrestage:[]},"1980-04-05",false,false],
    ["explicit-removal",{geburtstag:"1980-04-05",profilJahrestage:[wedding,{typ:"birthday",datum:"1980-04-05"}]},"",true,true]
  ];
  return cases.map(([name,input,expected,remove,w])=>{
    const k=JSON.parse(JSON.stringify(input)), before=JSON.stringify(k);
    const result=run(k,true,{jahrestage:[]},remove);
    const rows=result.data.profilJahrestage;
    const birthdays=rows.filter(x=>["birthday","Geburtstag"].includes(x.typ));
    const valid=result.data.geburtstag===expected&&birthdays.length===(expected?1:0)&&
      (!w||JSON.stringify(rows.find(x=>x.id===wedding.id))===JSON.stringify(wedding))&&
      (expected!=="--02-29"||birthdays[0]?.jahrUnbekannt===true)&&
      before===JSON.stringify(k)&&(name!=="typed-authority"||birthdays[0]?.id===b.id);
    return {name,pass:valid,actual:result.data.geburtstag,expected};
  });
}
if (require.main===module) { const fs=require("node:fs"); for(const p of process.argv.slice(2)) console.log(JSON.stringify({path:p,results:probe(fs.readFileSync(p,"utf8"))})); }
module.exports={probe};
