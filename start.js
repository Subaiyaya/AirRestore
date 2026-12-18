module.exports = {daemon:true,run:[
  {method:"shell.run",params:{venv:"env",message:"airrestore-web --no-browser",on:[{event:"/http:\\/\\/127\\.0\\.0\\.1:[0-9]+/",done:true}]}},
  {method:"local.set",params:{url:"{{input.event[0]}}"}}
]}
