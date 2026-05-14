'use client';

import React, { useState } from 'react';
import { MessageSquare, Zap, Send } from 'lucide-react';
import { postChat, ApiError, isAbortError } from '@/src/lib/api';

interface Mensagem {
  role: 'user' | 'assistant';
  content: string;
}

export default function CopilotoPage() {
  const [messages, setMessages] = useState<Mensagem[]>([
    {
      role: 'assistant',
      content:
        'Olá! Sou o agente de ofertas primárias. Posso filtrar debêntures, CRIs, CRAs e CDBs por distribuidor (BTG/XP), explicar anomalias, ou contextualizar com macro/COPOM. Pergunte algo.'
    }
  ]);
  const [input, setInput] = useState('');
  const [pensando, setPensando] = useState(false);

  const handleSend = async () => {
    const pergunta = input.trim();
    if (!pergunta || pensando) return;

    setMessages((prev) => [...prev, { role: 'user', content: pergunta }]);
    setInput('');
    setPensando(true);

    let conteudo: string;
    try {
      const resposta = await postChat(pergunta);
      conteudo = resposta.response;
    } catch (err) {
      if (isAbortError(err)) {
        setPensando(false);
        return;
      }
      if (err instanceof ApiError) {
        const fonte = err.fonteIndisponivel ? ` (${err.fonteIndisponivel})` : '';
        conteudo = `⚠️ ${err.message}${fonte}${err.dica ? `\n\n${err.dica}` : ''}`;
      } else {
        conteudo = `⚠️ Falha inesperada: ${(err as Error).message}`;
      }
    }

    setMessages((prev) => [...prev, { role: 'assistant', content: conteudo }]);
    setPensando(false);
  };

  const sugestoes = [
    'Quais debêntures incentivadas BTG estão mais quentes?',
    'Compare CRI e CRA com IPCA+',
    'O que muda com o próximo COPOM?',
    'Mostre ofertas com janela urgente'
  ];

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto', display: 'flex', flexDirection: 'column', height: '100%', minHeight: 'calc(100vh - 80px)' }}>
      <h1 className="flex items-center" style={{ marginBottom: '8px' }}>
        <MessageSquare style={{ marginRight: '12px', color: 'var(--primary-light)' }} />
        Co-Piloto AI
      </h1>
      <p style={{ marginBottom: '24px' }}>Assistente analítico contextual integrado ao motor de mercado</p>

      <div style={{ display: 'grid', gridTemplateColumns: '2.5fr 1fr', gap: '24px', flex: 1 }}>
        
        {/* Chat Area */}
        <div style={{ display: 'flex', flexDirection: 'column', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '12px', overflow: 'hidden' }}>
          <div style={{ flex: 1, padding: '24px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {messages.map((m, i) => (
              <div key={i} style={{
                alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                background: m.role === 'user' ? 'var(--primary)' : 'var(--surface-hover)',
                color: m.role === 'user' ? '#fff' : 'var(--text-primary)',
                padding: '16px 20px',
                borderRadius: '12px',
                border: m.role === 'user' ? 'none' : '1px solid var(--border)',
                maxWidth: '80%',
                lineHeight: 1.6,
                whiteSpace: 'pre-wrap'
              }}>
                {m.role === 'assistant' && <div style={{ fontSize: '13px', color: 'var(--primary-light)', marginBottom: '8px', fontWeight: 600 }}>🤖 Agente</div>}
                {m.role === 'user' && <div style={{ fontSize: '13px', color: 'rgba(255,255,255,0.7)', marginBottom: '8px', fontWeight: 600 }}>👤 Você</div>}
                <div>{m.content}</div>
              </div>
            ))}
            {pensando && (
              <div style={{
                alignSelf: 'flex-start',
                background: 'var(--surface-hover)',
                padding: '12px 16px',
                borderRadius: '12px',
                border: '1px solid var(--border)',
                color: 'var(--text-muted)',
                fontStyle: 'italic',
                fontSize: '13px'
              }}>
                Agente pensando…
              </div>
            )}
          </div>
          
          <div style={{ padding: '16px', background: 'var(--surface-hover)', borderTop: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', gap: '12px' }}>
              <input 
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && handleSend()}
                placeholder="Pergunte algo sobre o mercado de crédito..."
                style={{
                  flex: 1, padding: '14px', borderRadius: '8px', border: '1px solid var(--border)',
                  background: 'var(--background)', color: 'var(--text-primary)', fontSize: '15px'
                }}
              />
              <button 
                onClick={handleSend}
                style={{ padding: '0 24px', borderRadius: '8px', background: 'var(--primary)', color: 'white' }}>
                <Send size={18} />
              </button>
            </div>
            
            <div style={{ display: 'flex', gap: '8px', marginTop: '12px', overflowX: 'auto', paddingBottom: '4px' }}>
              {sugestoes.map(s => (
                <button key={s} onClick={() => setInput(s)} style={{
                  padding: '6px 12px', borderRadius: '9999px', background: 'rgba(255,255,255,0.05)',
                  border: '1px solid rgba(255,255,255,0.1)', fontSize: '12px', color: 'var(--text-muted)',
                  whiteSpace: 'nowrap'
                }}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Info lateral */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div style={{ background: 'var(--surface)', padding: '24px', borderRadius: '12px', border: '1px solid var(--border)' }}>
            <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--text-muted)', letterSpacing: '0.05em', marginBottom: '16px' }}>
              <Zap size={14} style={{ display: 'inline', marginRight: '6px', color: 'var(--warning)' }} />
              CAPACIDADES DO CO-PILOTO
            </div>
            <ul style={{ listStyle: 'none', fontSize: '13px', lineHeight: 2, color: 'var(--text-secondary)' }}>
              <li>• Comparar taxas entre instituições</li>
              <li>• Explicar movimentos de mercado</li>
              <li>• Analisar anomalias detectadas</li>
              <li>• Resumo da curva DI</li>
              <li>• Recomendações de portfólio</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
