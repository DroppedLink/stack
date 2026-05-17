import { useEffect, useState } from 'react';
import { api } from '../api';
import type { PronunciationEntry } from '../types';
import { ConfirmDialog } from '../components/ConfirmDialog';

export function PronunciationDict() {
  const [entries, setEntries] = useState<PronunciationEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [newWord, setNewWord] = useState('');
  const [newReplacement, setNewReplacement] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [editing, setEditing] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  const [editWord, setEditWord] = useState('');
  const [editReplacement, setEditReplacement] = useState('');
  const [editDesc, setEditDesc] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      setEntries(await api.listPronunciations());
    } catch (e) {
      console.error('Failed to load pronunciations:', e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const add = async () => {
    if (!newWord.trim() || !newReplacement.trim()) return;
    const fd = new FormData();
    fd.append('word', newWord.trim());
    fd.append('replacement', newReplacement.trim());
    fd.append('description', newDesc.trim());
    try {
      await api.addPronunciation(fd);
      setNewWord('');
      setNewReplacement('');
      setNewDesc('');
      load();
    } catch (e: any) {
      alert(e?.detail || 'Failed to add entry');
    }
  };

  const startEdit = (e: PronunciationEntry) => {
    setEditing(e.id);
    setEditWord(e.word);
    setEditReplacement(e.replacement);
    setEditDesc(e.description);
  };

  const saveEdit = async (id: string) => {
    const fd = new FormData();
    if (editWord.trim()) fd.append('word', editWord.trim());
    if (editReplacement.trim()) fd.append('replacement', editReplacement.trim());
    fd.append('description', editDesc.trim());
    try {
      await api.updatePronunciation(id, fd);
      setEditing(null);
      load();
    } catch (e: any) {
      alert(e?.detail || 'Failed to update');
    }
  };

  const del = async (id: string) => {
    await api.deletePronunciation(id);
    setDeleteTarget(null);
    load();
  };

  if (loading) return <div className="text-center text-gray-500 py-8 text-xs">Loading dictionary...</div>;

  return (
    <div className="space-y-3">
      <h3 className="text-xs font-medium text-gray-400 uppercase tracking-wide">Pronunciation Dictionary</h3>
      <p className="text-[10px] text-gray-600">Words listed here are automatically replaced in TTS output using case-insensitive matching.</p>

      {/* Add new entry */}
      <div className="flex items-end gap-2">
        <div className="flex-1">
          <label className="text-[10px] text-gray-500 block mb-0.5">Word</label>
          <input value={newWord} onChange={(e) => setNewWord(e.target.value)} placeholder="e.g. AI" className="w-full rounded bg-gray-900 border border-gray-700 px-2 py-1 text-xs text-gray-200 focus:border-indigo-500 focus:outline-none" />
        </div>
        <div className="flex-1">
          <label className="text-[10px] text-gray-500 block mb-0.5">Pronunciation</label>
          <input value={newReplacement} onChange={(e) => setNewReplacement(e.target.value)} placeholder="e.g. A.I." className="w-full rounded bg-gray-900 border border-gray-700 px-2 py-1 text-xs text-gray-200 focus:border-indigo-500 focus:outline-none" />
        </div>
        <div className="flex-1">
          <label className="text-[10px] text-gray-500 block mb-0.5">Note</label>
          <input value={newDesc} onChange={(e) => setNewDesc(e.target.value)} placeholder="optional" className="w-full rounded bg-gray-900 border border-gray-700 px-2 py-1 text-xs text-gray-200 focus:border-indigo-500 focus:outline-none" />
        </div>
        <button onClick={add} className="rounded bg-indigo-600 px-3 py-1 text-xs font-medium text-white hover:bg-indigo-500 shrink-0">Add</button>
      </div>

      {/* Entries list */}
      {entries.length === 0 && (
        <p className="text-gray-600 text-xs text-center py-4">No entries yet. Add words above to control pronunciation.</p>
      )}

      <div className="space-y-1 max-h-[400px] overflow-y-auto">
        {entries.map((e) => (
          <div key={e.id} className="rounded border border-gray-800 bg-gray-900/50 px-3 py-2 flex items-center gap-3 group">
            {editing === e.id ? (
              <>
                <input value={editWord} onChange={(ev) => setEditWord(ev.target.value)} className="w-24 rounded bg-gray-800 border border-gray-700 px-2 py-0.5 text-xs text-gray-200" />
                <span className="text-gray-600 text-xs">→</span>
                <input value={editReplacement} onChange={(ev) => setEditReplacement(ev.target.value)} className="w-24 rounded bg-gray-800 border border-gray-700 px-2 py-0.5 text-xs text-gray-200" />
                <input value={editDesc} onChange={(ev) => setEditDesc(ev.target.value)} placeholder="note" className="flex-1 rounded bg-gray-800 border border-gray-700 px-2 py-0.5 text-xs text-gray-400" />
                <button onClick={() => saveEdit(e.id)} className="text-[10px] text-indigo-400 hover:text-indigo-300">Save</button>
                <button onClick={() => setEditing(null)} className="text-[10px] text-gray-500 hover:text-gray-300">Cancel</button>
              </>
            ) : (
              <>
                <span className="text-xs text-gray-300 font-mono w-24 truncate">{e.word}</span>
                <span className="text-gray-600 text-xs">→</span>
                <span className="text-xs text-indigo-400 font-mono w-24 truncate">{e.replacement}</span>
                {e.description && <span className="text-[10px] text-gray-600 flex-1 truncate">{e.description}</span>}
                <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity ml-auto shrink-0">
                  <button onClick={() => startEdit(e)} className="text-[10px] text-gray-600 hover:text-indigo-400 px-1">Edit</button>
                  <button onClick={() => setDeleteTarget(e.id)} className="text-[10px] text-gray-600 hover:text-red-400 px-1">Delete</button>
                </div>
              </>
            )}
          </div>
        ))}
      </div>
      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete Pronunciation"
        message="This pronunciation entry will be permanently removed."
        confirmLabel="Delete"
        variant="danger"
        onConfirm={() => deleteTarget && del(deleteTarget)}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
