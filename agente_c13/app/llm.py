"""Adaptador del modelo: el LLM propone JSON, NO ejecuta tools ni administra grafo."""
from __future__ import annotations
import json
import os
import time
from typing import TypeVar
import httpx
from dotenv import load_dotenv
from pydantic import BaseModel
from .events import emit

load_dotenv()
T=TypeVar('T',bound=BaseModel)

async def ask_llm(actor:str, instructions:str, payload:dict, schema:type[T]) -> T:
    default_provider='anthropic' if os.getenv('ANTHROPIC_API_KEY') else 'gemini'
    provider=os.getenv('LLM_PROVIDER',default_provider).lower().strip()
    start=time.perf_counter()
    model={'gemini':os.getenv('GEMINI_MODEL','gemini-3.1-flash-lite'),
           'anthropic':os.getenv('ANTHROPIC_MODEL','claude-sonnet-5-5')}.get(provider,os.getenv('DEEPSEEK_MODEL','deepseek-chat'))
    # Sólo en local y con opt-in: exponer instrucciones/entrada para explicar prompts en clase.
    trace_prompts=os.getenv('LAB_TRACE_PROMPTS','0')=='1'
    emit(actor,'llm_called', provider=provider, model=model, schema=schema.__name__,
         input_keys=list(payload),
         instructions_preview=instructions[:900] if trace_prompts else '(oculto; LAB_TRACE_PROMPTS=1)',
         input_preview=json.dumps(payload,ensure_ascii=False,default=str)[:900] if trace_prompts else '(oculto)')
    if provider == 'gemini':
        from google import genai
        api_key=os.getenv('GEMINI_API_KEY','')
        if not api_key: raise RuntimeError('Falta GEMINI_API_KEY en .env')
        client=genai.Client(api_key=api_key)
        try:
            response=await client.aio.models.generate_content(
                model=model,
                contents=json.dumps(payload,ensure_ascii=False),
                config={'system_instruction':instructions,'temperature':0,
                        'response_mime_type':'application/json',
                        'response_json_schema':schema.model_json_schema()},
            )
            answer=schema.model_validate_json(response.text)
            meta=getattr(response,'usage_metadata',None)
            tokens={'input_tokens':getattr(meta,'prompt_token_count',None),
                    'output_tokens':getattr(meta,'candidates_token_count',None)} if meta else {}
        finally:
            await client.aio.aclose()
    elif provider == 'deepseek':
        key=os.getenv('DEEPSEEK_API_KEY','')
        if not key: raise RuntimeError('Falta DEEPSEEK_API_KEY en .env')
        base=os.getenv('DEEPSEEK_BASE_URL','https://api.deepseek.com').rstrip('/')
        async with httpx.AsyncClient(timeout=50.0) as client:
            response=await client.post(base+'/chat/completions',
                headers={'Authorization': f'Bearer {key}'},
                json={'model':model,'temperature':0,'response_format':{'type':'json_object'},
                      'messages':[{'role':'system','content': instructions+'\nRespondé sólo JSON válido conforme al schema provisto.'},
                                  {'role':'user','content':json.dumps({'input':payload,'schema':schema.model_json_schema()},ensure_ascii=False)}]})
            response.raise_for_status()
            response_data=response.json()
            answer=schema.model_validate_json(response_data['choices'][0]['message']['content'])
            usage=response_data.get('usage') or {}
            tokens={'input_tokens':usage.get('prompt_tokens'),
                    'output_tokens':usage.get('completion_tokens')}
    elif provider == 'anthropic':
        import anthropic
        if not os.getenv('ANTHROPIC_API_KEY'): raise RuntimeError('Falta ANTHROPIC_API_KEY en .env')
        # Igual que DeepSeek: schema en el mensaje. La salida estricta de Claude no admite claves libres (tool_args).
        async with anthropic.AsyncAnthropic() as client:
            response=await client.messages.create(
                model=model,max_tokens=16000,output_config={'effort':'low'},
                system=instructions+'\nRespondé sólo JSON válido conforme al schema provisto, sin texto alrededor.',
                messages=[{'role':'user','content':json.dumps({'input':payload,'schema':schema.model_json_schema()},ensure_ascii=False)}])
        if response.stop_reason=='refusal': raise ValueError('Claude rechazó la solicitud')
        text=''.join(block.text for block in response.content if block.type=='text').strip()
        answer=schema.model_validate_json(text.removeprefix('```json').removesuffix('```'))
        tokens={'input_tokens':response.usage.input_tokens,'output_tokens':response.usage.output_tokens}
    else:
        raise ValueError('Proveedor no soportado (gemini/deepseek/anthropic)')
    emit(actor,'llm_returned',schema=schema.__name__,latency_ms=round((time.perf_counter()-start)*1000),
         token_usage=tokens,
         structured_result_preview=json.dumps(answer.model_dump(),ensure_ascii=False,default=str)[:1200])
    return answer
