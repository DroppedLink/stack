import { useState, useEffect, useRef, useCallback } from 'react';
import type { ImageGeneration } from '../types';
import { api } from '../api';
import { useToast } from './Toast';

interface Props {
  refreshTrigger?: number;
}

export function ImageGallery({ refreshTrigger }: Props) {
  const [generations, setGenerations] = useState<ImageGeneration[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [starredFilter, setStarredFilter] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [previewImage, setPreviewImage] = useState<{ url: string; gen: ImageGeneration; index: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [hasMore, setHasMore] = useState(true);
  const [offset, setOffset] = useState(0);
  const limit = 20;
  const { addToast } = useToast();
  const searchTimer = useRef<ReturnType<typeof setTimeout>>();

  const loadGenerations = useCallback(async (reset?: boolean) => {
    try {
      const currentOffset = reset ? 0 : offset;
      const result = await api.listImageHistory({
        search: searchQuery || undefined,
        starred: starredFilter || undefined,
        limit,
        offset: currentOffset,
      });
      if (reset) {
        setGenerations(result);
        setOffset(limit);
      } else {
        setGenerations((prev) => [...prev, ...result]);
        setOffset(currentOffset + limit);
      }
      setHasMore(result.length === limit);
    } catch {
      // API may not be available yet
    } finally {
      setLoading(false);
    }
  }, [searchQuery, starredFilter, offset]);

  useEffect(() => {
    loadGenerations(true);
  }, [refreshTrigger]);

  // Debounced search
  useEffect(() => {
    clearTimeout(searchTimer.current);
    searchTimer.current = setTimeout(() => {
      setOffset(0);
      loadGenerations(true);
    }, 300);
    return () => clearTimeout(searchTimer.current);
  }, [searchQuery, starredFilter]);

  async function toggleStar(gen: ImageGeneration) {
    try {
      await api.updateImageHistory(gen.id, { starred: !gen.starred });
      setGenerations((prev) =>
        prev.map((g) => (g.id === gen.id ? { ...g, starred: !g.starred } : g))
      );
    } catch {
      addToast('Failed to update', 'error');
    }
  }

  async function deleteGen(id: string) {
    try {
      await api.deleteImageHistory(id);
      setGenerations((prev) => prev.filter((g) => g.id !== id));
      setConfirmDelete(null);
    } catch {
      addToast('Failed to delete', 'error');
    }
  }

  async function downloadImage(gen: ImageGeneration, index: number, format: string) {
    try {
      const url = api.getImageFileUrl(gen.id, index, format);
      const resp = await fetch(url);
      if (!resp.ok) throw new Error('Download failed');
      const blob = await resp.blob();
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = `${gen.config.prompt.slice(0, 30).replace(/[^a-zA-Z0-9]/g, '_')}_${index + 1}.${format}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
    } catch {
      addToast('Download failed', 'error');
    }
  }

  const completed = generations.filter((g) => g.status === 'completed');

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-800 px-4 py-2">
        <div className="flex items-center gap-3">
          <span className="text-xs text-gray-500 dark:text-gray-400">
            {completed.length} image{completed.length !== 1 ? 's' : ''}
          </span>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setStarredFilter(false)}
              className={`px-2 py-0.5 text-xs rounded ${!starredFilter ? 'text-pink-700 dark:text-pink-300' : 'text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300'}`}
            >
              All
            </button>
            <button
              onClick={() => setStarredFilter(true)}
              className={`px-2 py-0.5 text-xs rounded ${starredFilter ? 'text-pink-700 dark:text-pink-300' : 'text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300'}`}
            >
              Starred
            </button>
          </div>
        </div>
        <input
          type="text"
          placeholder="Search prompts..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="w-40 rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1 text-xs text-gray-900 dark:text-gray-300 focus:border-pink-500 focus:outline-none placeholder-gray-400 dark:placeholder-gray-500"
        />
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-3">
        {loading ? (
          <div className="flex h-full items-center justify-center">
            <span className="text-xs text-gray-400 dark:text-gray-600">Loading...</span>
          </div>
        ) : completed.length === 0 ? (
          <div className="flex h-full items-center justify-center">
            <p className="text-xs text-gray-400 dark:text-gray-600">
              {searchQuery || starredFilter ? 'No matching images found' : 'No images generated yet'}
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2">
            {completed.map((gen) => {
              const firstImageIndex = 0;
              return (
                <div
                  key={gen.id}
                  className="group relative rounded-lg border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 overflow-hidden"
                >
                  {/* Thumbnail */}
                  <div
                    className="cursor-pointer aspect-square bg-gray-100 dark:bg-gray-800"
                    onClick={() => setPreviewImage({ url: api.getImageFileUrl(gen.id, firstImageIndex), gen, index: firstImageIndex })}
                  >
                    <img
                      src={api.getImageThumbnailUrl(gen.id, firstImageIndex)}
                      alt={gen.config.prompt}
                      className="w-full h-full object-cover"
                      loading="lazy"
                    />
                  </div>

                  {/* Info overlay at bottom */}
                  <div className="p-2 space-y-1">
                    <p className="text-[11px] text-gray-700 dark:text-gray-300 line-clamp-2 leading-tight">
                      {gen.config.prompt}
                    </p>
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] text-gray-400 dark:text-gray-600">
                        {formatDate(gen.created_at)}
                      </span>
                      <div className="flex items-center gap-1">
                        <button
                          onClick={() => toggleStar(gen)}
                          className={`text-xs ${gen.starred ? 'text-yellow-500 dark:text-yellow-400' : 'text-gray-300 dark:text-gray-600 hover:text-yellow-500'}`}
                        >
                          {gen.starred ? '★' : '☆'}
                        </button>
                      </div>
                    </div>

                    {/* Actions (show on hover) */}
                    <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                      <div className="relative group/dl">
                        <button className="rounded px-1.5 py-0.5 text-[10px] text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800">
                          Download
                        </button>
                        <div className="absolute left-0 bottom-full mb-1 hidden group-hover/dl:flex flex-col rounded border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-lg z-10 py-0.5 min-w-[60px]">
                          {(['png', 'jpeg', 'webp'] as const).map((fmt) => (
                            <button
                              key={fmt}
                              onClick={(e) => { e.stopPropagation(); downloadImage(gen, 0, fmt); }}
                              className="px-2 py-1 text-[10px] text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700 text-left uppercase"
                            >
                              .{fmt}
                            </button>
                          ))}
                        </div>
                      </div>
                      {confirmDelete === gen.id ? (
                        <div className="flex gap-1 ml-auto">
                          <button
                            onClick={() => deleteGen(gen.id)}
                            className="rounded bg-red-100 dark:bg-red-900/60 px-1.5 py-0.5 text-[10px] text-red-700 dark:text-red-300"
                          >
                            Delete
                          </button>
                          <button
                            onClick={(e) => { e.stopPropagation(); setConfirmDelete(null); }}
                            className="rounded px-1.5 py-0.5 text-[10px] text-gray-500 dark:text-gray-400"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          onClick={(e) => { e.stopPropagation(); setConfirmDelete(gen.id); }}
                          className="ml-auto rounded px-1.5 py-0.5 text-[10px] text-gray-400 dark:text-gray-500 hover:text-red-600 dark:hover:text-red-400 transition-colors"
                        >
                          Delete
                        </button>
                      )}
                    </div>

                    {/* Image count badge */}
                    {gen.image_paths.length > 1 && (
                      <span className="absolute top-1.5 right-1.5 rounded-full bg-black/60 px-1.5 py-0.5 text-[10px] text-white">
                        {gen.image_paths.length}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Load more */}
        {hasMore && completed.length > 0 && (
          <div className="flex justify-center py-3">
            <button
              onClick={() => loadGenerations()}
              className="rounded px-3 py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
            >
              Load more
            </button>
          </div>
        )}
      </div>

      {/* Full-size preview modal */}
      {previewImage && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
          onClick={() => setPreviewImage(null)}
        >
          <div className="relative max-w-5xl max-h-[90vh]" onClick={(e) => e.stopPropagation()}>
            <img
              src={previewImage.url}
              alt="Full size preview"
              className="max-w-full max-h-[90vh] object-contain rounded-lg"
            />
            <button
              onClick={() => setPreviewImage(null)}
              className="absolute top-2 right-2 rounded-full bg-black/60 p-1.5 text-white hover:bg-black/80 transition-colors"
            >
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>

            {/* Navigation for multi-image generations */}
            {previewImage.gen.image_paths.length > 1 && (
              <div className="absolute bottom-14 left-1/2 -translate-x-1/2 flex gap-2">
                {previewImage.gen.image_paths.map((_, idx) => (
                  <button
                    key={idx}
                    onClick={(e) => {
                      e.stopPropagation();
                      setPreviewImage({
                        url: api.getImageFileUrl(previewImage.gen.id, idx),
                        gen: previewImage.gen,
                        index: idx,
                      });
                    }}
                    className={`rounded-full w-3 h-3 transition-colors ${
                      idx === previewImage.index
                        ? 'bg-white'
                        : 'bg-white/40 hover:bg-white/70'
                    }`}
                  />
                ))}
              </div>
            )}

            {/* Download bar */}
            <div className="absolute bottom-2 left-1/2 -translate-x-1/2 flex items-center gap-1.5 rounded-lg bg-black/60 px-3 py-1.5">
              {(['png', 'jpeg', 'webp'] as const).map((fmt) => (
                <button
                  key={fmt}
                  onClick={(e) => {
                    e.stopPropagation();
                    downloadImage(previewImage.gen, previewImage.index, fmt);
                  }}
                  className="rounded px-2 py-0.5 text-[10px] text-white hover:bg-white/20 transition-colors uppercase"
                >
                  .{fmt}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function formatDate(iso: string): string {
  try {
    const d = new Date(iso);
    const now = new Date();
    const diffMs = now.getTime() - d.getTime();
    const diffMin = Math.floor(diffMs / 60000);
    if (diffMin < 1) return 'just now';
    if (diffMin < 60) return `${diffMin}m ago`;
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return `${diffHr}h ago`;
    const diffDay = Math.floor(diffHr / 24);
    if (diffDay < 7) return `${diffDay}d ago`;
    return d.toLocaleDateString();
  } catch {
    return '';
  }
}
