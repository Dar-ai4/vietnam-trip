// Google Apps Script: bound to a private Google spreadsheet.
// Run setup() once in the editor. Only the server-side API key can read/write.
const TAB = "TripData";
const CHUNKS = 30;
const CHUNK_SIZE = 40000;

function setup() {
  const props = PropertiesService.getScriptProperties();
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  if (!ss) throw new Error("Open this script from Extensions → Apps Script inside your Google Sheet.");
  if (props.getProperty("SPREADSHEET_ID") && props.getProperty("SPREADSHEET_ID") !== ss.getId())
    throw new Error("This script is already bound to another spreadsheet.");
  const key = props.getProperty("API_KEY") || (Utilities.getUuid().replace(/-/g,"") + Utilities.getUuid().replace(/-/g,""));
  props.setProperties({SPREADSHEET_ID: ss.getId(), API_KEY: key});
  let sheet = ss.getSheetByName(TAB);
  if (!sheet) {
    sheet = ss.insertSheet(TAB);
    sheet.getRange(1,1,1,2).setValues([["Revision","Encoded chunks"]]);
    sheet.setFrozenRows(1);
  }
  if (sheet.getMaxColumns() < CHUNKS+2) sheet.insertColumnsAfter(sheet.getMaxColumns(),CHUNKS+2-sheet.getMaxColumns());
  SpreadsheetApp.flush();
  console.log("API_KEY (copy only into Streamlit Secrets): "+key);
}

function jsonOut(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);
}

function matches(a,b) {
  if(typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let dif=0;
  for(let i=0;i<a.length;i++) dif |= a.charCodeAt(i)^b.charCodeAt(i);
  return dif===0;
}

function readPlan(sheet) {
  const row=sheet.getRange(2,1,1,CHUNKS+2).getValues()[0];
  if(row[0]==="") return null;
  const revision=Number(row[0]), count=Number(row[1]);
  if(!Number.isInteger(revision)||revision<0||!Number.isInteger(count)||count<1||count>CHUNKS) throw new Error("Invalid state");
  const encoded=row.slice(2,2+count).map(x=>{
    if(typeof x!=="string"||!x.startsWith("b:")) throw new Error("Invalid state");
    return x.slice(2);
  }).join("");
  const data=JSON.parse(Utilities.newBlob(Utilities.base64DecodeWebSafe(encoded)).getDataAsString("UTF-8"));
  return {data:data,revision:revision};
}

function valid(data) {
  return data && typeof data==="object" && !Array.isArray(data) &&
    data.trip && data.packing && data.shopping && Array.isArray(data.saved) &&
    Array.isArray(data.plan) && Array.isArray(data.expenses) &&
    typeof data.notes==="string" && Number.isFinite(data.budget) &&
    ["EUR","RUB","USD","VND"].includes(data.currency);
}

function writePlan(sheet,data,revision) {
  if(!valid(data)) throw new Error("Invalid plan");
  const encoded=Utilities.base64EncodeWebSafe(JSON.stringify(data),Utilities.Charset.UTF_8);
  const chunks=encoded.match(new RegExp(".{1,"+CHUNK_SIZE+"}","g")) || [];
  if(chunks.length>CHUNKS) throw new Error("Plan too large");
  const row=[revision,chunks.length,...chunks.map(c=>"b:"+c)];
  while(row.length<CHUNKS+2)row.push("");
  sheet.getRange(2,1,1,row.length).setValues([row]);
  SpreadsheetApp.flush();
  return {data:data,revision:revision};
}

function doGet() { return jsonOut({status:"private_endpoint"}); }

function doPost(e) {
  let lock;
  try {
    if(!e || !e.postData || e.postData.contents.length>1500000) return jsonOut({status:"error"});
    const body=JSON.parse(e.postData.contents);
    const props=PropertiesService.getScriptProperties();
    const key=props.getProperty("API_KEY");
    if(!key || !matches(body.api_key,key)) return jsonOut({status:"denied"});
    if(body.action!=="read" && body.action!=="cas") return jsonOut({status:"error"});
    lock=LockService.getScriptLock();
    if(!lock.tryLock(20000)) return jsonOut({status:"busy"});
    const sheet=SpreadsheetApp.openById(props.getProperty("SPREADSHEET_ID")).getSheetByName(TAB);
    if(!sheet) return jsonOut({status:"error"});
    let current=readPlan(sheet);
    if(body.action==="read") {
      if(!current) current=writePlan(sheet,body.initial,0);
      return jsonOut({status:"ok",...current});
    }
    if(!current) return jsonOut({status:"error"});
    if(body.expected!==current.revision) return jsonOut({status:"conflict",...current});
    return jsonOut({status:"ok",...writePlan(sheet,body.data,current.revision+1)});
  } catch (error) {
    // Don't log the request body or credentials.
    return jsonOut({status:"error"});
  } finally {
    if(lock && lock.hasLock()) lock.releaseLock();
  }
}
