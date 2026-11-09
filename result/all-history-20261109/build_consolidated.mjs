import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import {Workbook} from '@oai/artifact-tool';

const directory=new URL('./',import.meta.url);
const data=JSON.parse(await fs.readFile(new URL('consolidated_data.json',directory),'utf8'));
const matrix=[data.headers,...data.rows];
function column(n){let s='';while(n){n--;s=String.fromCharCode(65+n%26)+s;n=Math.floor(n/26);}return s;}
const workbook=await Workbook.fromCSV(matrix.map(row=>row.map(csvCell).join(',')).join('\r\n'),{sheetName:'全部历史观测'});
const sheet=workbook.worksheets.getItem('全部历史观测');
const range=sheet.getRange(`A1:${column(data.headers.length)}${matrix.length}`);
// The runtime exposes ISO-looking text as Date objects on readback. Prove
// instant equality, then retain the source timezone/text in the CSV.
const exported=range.values.map((row,i)=>row.map((value,j)=>
  value instanceof Date && value.getTime()===Date.parse(matrix[i][j]) ? matrix[i][j] : value));
if(JSON.stringify(exported)!==JSON.stringify(matrix)){
  for(let i=0;i<matrix.length;i++)for(let j=0;j<matrix[i].length;j++)if(exported?.[i]?.[j]!==matrix[i][j]){
    console.log(JSON.stringify({row:i,col:j,expected:String(matrix[i][j]).slice(0,100),actual:String(exported?.[i]?.[j]).slice(0,100),actualType:typeof exported?.[i]?.[j]}));
    throw new Error('artifact_cell_roundtrip_mismatch');
  }
}
const inspection=await workbook.inspect({kind:'table',range:'全部历史观测!A1:L4',include:'values',tableMaxRows:4,tableMaxCols:12});
await fs.writeFile(new URL('artifact_inspection.json',directory),JSON.stringify(inspection));
function csvCell(value){const s=String(value??'NULL');return /[",\r\n]/.test(s)?`"${s.replaceAll('"','""')}"`:s;}
const csv='\ufeff'+exported.map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n';
const output=new URL('../全部历史采集数据汇总_20261109.csv',directory);
await fs.writeFile(new URL('../全部历史采集数据汇总_20261109.csv.tmp',directory),csv,'utf8');
await fs.rename(new URL('../全部历史采集数据汇总_20261109.csv.tmp',directory),output);
const result={rows:data.rows.length,columns:data.headers.length,sha256:crypto.createHash('sha256').update(csv).digest('hex'),bytes:Buffer.byteLength(csv),artifact_roundtrip:'all_cells_equal'};
await fs.writeFile(new URL('csv_verification.json',directory),JSON.stringify(result,null,2));
console.log(JSON.stringify(result));
