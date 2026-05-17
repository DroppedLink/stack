import { useState, useEffect } from 'react';
import type { Template } from '../types';
import { api } from '../api';
import { useToast } from '../components/Toast';
import { ConfirmDialog } from '../components/ConfirmDialog';

type Category = 'all' | 'chat' | 'music' | 'voice';

interface Props {
  onUseTemplate: (category: string, config: Record<string, unknown>) => void;
}

export function TemplatesView({ onUseTemplate }: Props) {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [category, setCategory] = useState<Category>('all');
  const [modal, setModal] = useState<'create' | 'edit' | null>(null);
  const [editTarget, setEditTarget] = useState<Template | null>(null);
  const [form, setForm] = useState({ name: '', category: 'chat' as string, description: '' });
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  const { addToast } = useToast();

  const load = async () => {
    try { setTemplates(await api.getTemplates(category === 'all' ? undefined : category)); } catch { /* ignore */ }
  };
  useEffect(() => { load(); }, [category]);

  const handleCreate = async () => {
    if (!form.name.trim()) return;
    try {
      await api.createTemplate({ name: form.name.trim(), category: form.category, description: form.description, config: '{}' });
      addToast('Template created', 'success');
      setModal(null); setForm({ name: '', category: 'chat', description: '' }); load();
    } catch { addToast('Failed to create template', 'error'); }
  };

  const handleEdit = async () => {
    if (!editTarget || !form.name.trim()) return;
    try {
      await api.updateTemplate(editTarget.id, { name: form.name.trim(), category: form.category, description: form.description });
      addToast('Template updated', 'success');
      setModal(null); setEditTarget(null); load();
    } catch { addToast('Failed to update template', 'error'); }
  };

  const handleDelete = async (id: string) => {
    try { await api.deleteTemplate(id); addToast('Template deleted', 'success'); load(); } catch { addToast('Failed to delete', 'error'); }
    setDeleteTarget(null);
  };

  const handleUse = async (t: Template) => {
    try {
      const updated = await api.useTemplate(t.id);
      const config = JSON.parse(t.config);
      onUseTemplate(t.category, config);
      addToast(`Applied "${t.name}"`, 'success');
    } catch { addToast('Failed to apply template', 'error'); }
  };

  const handlePin = async (t: Template) => {
    try { await api.pinTemplate(t.id); load(); } catch { addToast('Failed to toggle pin', 'error'); }
  };

  const openEdit = (t: Template) => {
    setEditTarget(t); setForm({ name: t.name, category: t.category, description: t.description }); setModal('edit');
  };

  const catBadge: Record<string, string> = { chat: 'bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300', music: 'bg-violet-100 text-violet-700 dark:bg-violet-900/40 dark:text-violet-300', voice: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300' };
  const tabs: Category[] = ['all', 'chat', 'music', 'voice'];

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-3">
        <div className="flex gap-1">
          {tabs.map(c => (
            <button key={c} onClick={() => setCategory(c)} className={`rounded px-3 py-1 text-xs capitalize transition-colors ${category === c ? 'bg-gray-200 dark:bg-gray-700 text-gray-900 dark:text-white' : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200'}`}>{c === 'all' ? 'All' : c}</button>
          ))}
        </div>
        <button onClick={() => { setForm({ name: '', category: 'chat', description: '' }); setModal('create'); }} className="rounded bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 transition-colors">Create Template</button>
      </div>
      <div className="flex-1 overflow-y-auto p-4">
        {templates.length === 0 ? (
          <div className="flex h-full items-center justify-center text-sm text-gray-400 dark:text-gray-600">No templates yet. Create one or save a config from Chat, Music, or Voice.</div>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {templates.map(t => (
              <div key={t.id} className={`rounded-lg border p-4 transition-colors ${t.pinned ? 'border-amber-300 bg-amber-50 dark:border-amber-700 dark:bg-amber-900/20' : 'border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-800'}`}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <button onClick={() => handlePin(t)} className={`text-sm ${t.pinned ? 'text-amber-500' : 'text-gray-300 dark:text-gray-600 hover:text-amber-400'}`} title={t.pinned ? 'Unpin' : 'Pin'}>★</button>
                      <h3 className="truncate text-sm font-medium">{t.name}</h3>
                    </div>
                    <div className="mt-1 flex items-center gap-2">
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${catBadge[t.category] || ''}`}>{t.category}</span>
                      {t.usage_count > 0 && <span className="text-[10px] text-gray-400">{t.usage_count} uses</span>}
                    </div>
                  </div>
                </div>
                {t.description && <p className="mt-2 line-clamp-2 text-xs text-gray-500 dark:text-gray-400">{t.description}</p>}
                <div className="mt-3 flex gap-1.5">
                  <button onClick={() => handleUse(t)} className="rounded bg-blue-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-blue-700">Use</button>
                  <button onClick={() => openEdit(t)} className="rounded border border-gray-200 dark:border-gray-600 px-2 py-1 text-[11px] text-gray-600 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-700">Edit</button>
                  <button onClick={() => setDeleteTarget(t.id)} className="rounded border border-gray-200 dark:border-gray-600 px-2 py-1 text-[11px] text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30">Delete</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete Template"
        message="This template will be permanently deleted. This action cannot be undone."
        confirmLabel="Delete"
        variant="danger"
        onConfirm={() => deleteTarget && handleDelete(deleteTarget)}
        onCancel={() => setDeleteTarget(null)}
      />
      {modal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40" onClick={() => { setModal(null); setEditTarget(null); }}>
          <div className="w-96 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 shadow-xl" onClick={e => e.stopPropagation()}>
            <h3 className="mb-4 text-sm font-semibold">{modal === 'create' ? 'Create Template' : 'Edit Template'}</h3>
            <div className="space-y-3">
              <input type="text" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} placeholder="Template name" className="w-full rounded border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-900 px-3 py-2 text-sm text-gray-900 dark:text-gray-100 focus:border-blue-500 focus:outline-none" />
              <select value={form.category} onChange={e => setForm(f => ({ ...f, category: e.target.value }))} className="w-full rounded border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-900 px-3 py-2 text-sm text-gray-900 dark:text-gray-100 focus:border-blue-500 focus:outline-none">
                <option value="chat">Chat</option><option value="music">Music</option><option value="voice">Voice</option>
              </select>
              <textarea value={form.description} onChange={e => setForm(f => ({ ...f, description: e.target.value }))} placeholder="Description (optional)" rows={2} className="w-full resize-none rounded border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-900 px-3 py-2 text-sm text-gray-900 dark:text-gray-100 focus:border-blue-500 focus:outline-none" />
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <button onClick={() => { setModal(null); setEditTarget(null); }} className="rounded px-3 py-1.5 text-xs text-gray-500 hover:text-gray-700 dark:hover:text-gray-300">Cancel</button>
              <button onClick={modal === 'create' ? handleCreate : handleEdit} className="rounded bg-blue-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-blue-700">{modal === 'create' ? 'Create' : 'Save'}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
