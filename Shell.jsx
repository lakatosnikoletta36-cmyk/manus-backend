import React, { useState, useEffect, useRef } from 'react';
import Avatar from '../components/Avatar';
import { processManus, fetchMessages } from '@/lib/api';
import StatusLog from '../components/StatusLog';

const Shell = ({ user }) => {
  const [msg, setMsg] = useState("");
  const [chat, setChat] = useState([]);
  const [loading, setLoading] = useState(false);
  const [statusEvents, setStatusEvents] = useState([]);
  const chatEndRef = useRef(null);

  useEffect(() => {
    loadHistory();
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat]);

  const loadHistory = async () => {
    try {
      const msgs = await fetchMessages();
      setChat(msgs);
    } catch (err) {
      console.error("Failed to fetch messages", err);
    }
  };

  const handleSend = async (e) => {
    if (e.key !== 'Enter' || !msg.trim() || loading) return;
    
    const userText = msg;
    setMsg("");
    setLoading(true);
    
    // Optimistic update
    setChat(prev => [...prev, { role: 'user', content: userText }]);

    try {
      const res = await processManus({ text: userText });
      setChat(prev => [...prev, { role: 'assistant', content: res.speech, mood: res.mood }]);
      setStatusEvents(res.status_events || []);
    } catch (err) {
      console.error("Manus error", err);
      setChat(prev => [...prev, { role: 'assistant', content: "Hiba történt a kapcsolódás közben..." }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-black text-cyan-400 flex flex-col font-mono">
      {/* 3D AVATAR */}
      <div className="h-[350px] w-full border-b border-white/5 relative">
        <Avatar user={user} />
        <div className="absolute bottom-4 right-4 max-w-[200px]">
          <StatusLog events={statusEvents} />
        </div>
      </div>

      {/* CHAT AREA */}
      <div className="flex-1 overflow-y-auto p-6 space-y-4 custom-scrollbar">
        {chat.map((m, i) => (
          <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div className={`max-w-[80%] p-4 rounded-lg border ${
              m.role === 'user' 
                ? 'bg-cyan-400/5 border-cyan-400/20 text-white' 
                : 'bg-white/5 border-white/10 text-cyan-400'
            }`}>
              <p className="text-[10px] uppercase tracking-widest opacity-50 mb-1">
                {m.role === 'user' ? 'Gazda' : 'MANUS'}
              </p>
              <p className="leading-relaxed">{m.content}</p>
            </div>
          </div>
        ))}
        <div ref={chatEndRef} />
      </div>

      {/* INPUT */}
      <div className="p-6 border-t border-white/5 bg-black/50 backdrop-blur-xl">
        <div className="relative max-w-4xl mx-auto">
          <input 
            type="text" 
            value={msg}
            onChange={(e) => setMsg(e.target.value)}
            onKeyDown={handleSend}
            disabled={loading}
            placeholder={loading ? "MANUS gondolkodik..." : "Küldj üzenetet..."} 
            className="w-full bg-white/5 border border-white/10 text-white px-6 py-4 rounded-xl focus:outline-none focus:border-cyan-400/50 transition-all placeholder:text-white/20"
          />
          {loading && (
            <div className="absolute right-4 top-1/2 -translate-y-1/2">
              <div className="w-5 h-5 border-2 border-cyan-400 border-t-transparent rounded-full animate-spin" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default Shell;
