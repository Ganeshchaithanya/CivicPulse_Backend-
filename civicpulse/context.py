"""Versioned shared context broker backed by the actual MCP server/SQLite."""
class CaseContext:
 def __init__(self,tools,citizen_id,record):
  self.tools=tools;self.owner=citizen_id;self.id=record['context_id'];self.revision=record['revision']
 @classmethod
 async def start(cls,tools,citizen_id,input_snapshot):
  return cls(tools,citizen_id,await tools.call('context_start',citizen_id=citizen_id,input_snapshot=input_snapshot))
 async def read(self):
  r=await self.tools.call('context_read',context_id=self.id,citizen_id=self.owner)
  if r.get('status')=='denied' or r['revision']!=self.revision:raise RuntimeError('Shared context changed or denied; no unsafe write')
  return r['state']
 async def set(self,stage,value):
  r=await self.tools.call('context_append',context_id=self.id,citizen_id=self.owner,expected_revision=self.revision,stage=stage,value=value)
  if r.get('status') in ('denied','conflict','blocked'):raise RuntimeError('Shared context update failed')
  self.revision=r['revision'];return value
 async def latest(self):
  return (await self.read())['latest']
 async def finish(self,result):
  await self.set('outcome',{k:v for k,v in result.items() if k not in ('trace','interpretation','duplicate_assessment','risk','evaluation')})
  return {**result,'context_id':self.id,'context_revision':self.revision}
