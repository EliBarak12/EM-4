// Run the upstream handlers over stdio without an HTTP listener. No live ticket writes.
const fs = require("node:fs");
const journal = process.argv[3];
let seed = 189;
const server = require(process.argv[2]);
if (server.name === "intercom-fake") {
  // Replay only local synthetic writes. Keep generated ticket IDs stable across batches.
  Math.random = () => ((seed = (1664525 * seed + 1013904223) >>> 0) / 4294967296);
  for (const [title, description, email] of [
      ["Duplicate invoice","Charged twice for order A71","dana@example.test"],
      ["CSV export","My file has missing rows","sam@example.test"],
      ["Receipt missing","No receipt for order A89","dana@example.test"]]) {
    server.handleMessage({id:1, method:"tools/call",params:{name:"create_ticket",arguments:{title,description,contact_email:email}}});
  }
  if (fs.existsSync(journal)) {
    for (const line of fs.readFileSync(journal, "utf8").split("\n").filter(Boolean)) {
      server.handleMessage(JSON.parse(line));
    }
  }
}
require("node:readline").createInterface({input:process.stdin}).on("line",line=>{
  const request = JSON.parse(line);
  const response = server.handleMessage(request);
  if (server.name === "intercom-fake" && request.method === "tools/call" &&
      ["create_ticket", "update_ticket"].includes(request.params.name)) {
    fs.appendFileSync(journal, line+"\n");
  }
  if(response) process.stdout.write(JSON.stringify({jsonrpc:"2.0",...response})+"\n");
});
