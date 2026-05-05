'use client';

import React, { useState } from 'react';
import { MessageSquare, Zap, Send } from 'lucide-react';

export default function CopilotoPage() {
  const [messages, setMessages] = useState([
    { role: 'assistant', content: 'Olá! Sou seu Motor XAI e Co-Piloto. Estou conectado à rede de 20 instituições e monitorando 128 ofertas. Como posso ajudar com sua alocação hoje?' }
  ]);
  const [input, setInput] = useState('');

  const handleSend = () => {
    if (!input.trim()) return;

    const newMsgs = [...messages, { role: 'user', content: input }];
    setMessages(newMsgs);
    setInput('');
    
    // Simula resposta XAI
    setTimeout(() => {
      let resposta = `Com base nos dados atuais, a curva DI precifica estabilidade com leve viés de queda. Sugiro analisarmos o Screener para ofertas ${input.includes('CDB') ? 'de CDB ' : ''}com score acima de 85/100.`;
      
      if (input.toLowerCase().includes('lci') || input.toLowerCase().includes('lca')) {
        resposta = `O spread ajustado a risco entre LCI e CDB está comprimido hoje. Instituições médias estão oferecendo LCI a 93% do CDI, que para a alíquota de 22,5% equivale a quase 120% do CDI. Posso redirecionar nosso filtro do screener para isso se quiser.`;
      }

      setMessages(prev => [...prev, { role: 'assistant', content: resposta }]);
    }, 800);
  };

  const sugestoes = [
    "Qual o melhor CDB hoje?",
    "Comparar LCI vs LCA",
    "Explicar a última anomalia do mercado",
    "Mostrar resumo da Curva DI"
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
                lineHeight: 1.6
              }}>
                {m.role === 'assistant' && <div style={{ fontSize: '13px', color: 'var(--primary-light)', marginBottom: '8px', fontWeight: 600 }}>🤖 Co-Piloto XAI</div>}
                {m.role === 'user' && <div style={{ fontSize: '13px', color: 'rgba(255,255,255,0.7)', marginBottom: '8px', fontWeight: 600 }}>👤 Você</div>}
                <div>{m.content}</div>
              </div>
            ))}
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
