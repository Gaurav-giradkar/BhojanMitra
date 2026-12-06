import { ImagePlus, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Button } from '../../components/ui/Button';
import { Banner, Card } from '../../components/ui/Surface';
import { ApiError, apiBlob, apiRequest } from '../../lib/apiClient';
import type { DonationDetail, DonationMedia } from './types';

const TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const MAX = 5 * 1024 * 1024;
const LIMIT = 6;

function Photo({
  m,
  orgId,
  canDelete,
  onDelete,
}: {
  m: DonationMedia;
  orgId: string;
  canDelete: boolean;
  onDelete: () => void;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let url: string | null = null;
    apiBlob(m.content_url, orgId).then(
      (b) => setSrc((url = URL.createObjectURL(b))),
      () => setFailed(true),
    );
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [m.content_url, orgId]);
  return (
    <figure
      className="relative overflow-hidden rounded-lg border border-line bg-paper-deep"
      data-testid={`photo-${m.id}`}
    >
      <div className="flex aspect-square items-center justify-center">
        {src ? (
          <img
            src={src}
            alt={m.original_filename ?? 'Donation photo'}
            className="h-full w-full object-cover"
          />
        ) : (
          <span className="text-xs text-ink-soft">{failed ? 'Unavailable' : 'Loading…'}</span>
        )}
      </div>
      {canDelete && (
        <button
          type="button"
          onClick={onDelete}
          aria-label="Remove photo"
          className="absolute right-1.5 top-1.5 rounded-md bg-card/90 p-1.5 text-chili hover:bg-card"
          data-testid={`photo-delete-${m.id}`}
        >
          <Trash2 size={14} />
        </button>
      )}
    </figure>
  );
}

export function PhotosSection({
  d,
  orgId,
  onChange,
}: {
  d: DonationDetail;
  orgId: string;
  onChange: () => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const editable = d.status === 'DRAFT';

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      onChange();
    } catch (x) {
      const e = x instanceof ApiError ? x : null;
      setMsg(
        e?.code === 'STORAGE_UNAVAILABLE'
          ? 'Photo upload is not available right now. You can continue without photos.'
          : (e?.message ?? 'Upload failed.'),
      );
    } finally {
      setBusy(false);
    }
  };

  const upload = (file: File) => {
    if (!TYPES.includes(file.type)) return setMsg('Only JPEG, PNG or WebP images are accepted.');
    if (file.size > MAX) return setMsg('Images must be 5 MB or smaller.');
    const fd = new FormData();
    fd.append('file', file);
    void act(() =>
      apiRequest(`/donations/${d.id}/media`, {
        method: 'POST',
        body: fd,
        activeOrganizationId: orgId,
      }),
    );
  };

  if (!editable && !d.media.length) return null;
  return (
    <Card
      title="Photos"
      testId="photos-section"
      actions={
        editable &&
        d.media.length < LIMIT && (
          <>
            <input
              ref={fileRef}
              type="file"
              accept={TYPES.join(',')}
              className="hidden"
              data-testid="photo-file-input"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = '';
                if (f) upload(f);
              }}
            />
            <Button
              variant="secondary"
              size="sm"
              loading={busy}
              icon={<ImagePlus size={14} />}
              onClick={() => fileRef.current?.click()}
              data-testid="photo-upload-button"
            >
              Add photo
            </Button>
          </>
        )
      }
    >
      {msg && (
        <div className="mb-3">
          <Banner tone="danger" title={msg} testId="photo-error" />
        </div>
      )}
      {d.media.length === 0 ? (
        <p className="text-sm text-ink-soft">
          No photos. Optional: up to {LIMIT} images, 5 MB each, while the donation is a draft.
        </p>
      ) : (
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
          {d.media.map((m) => (
            <Photo
              key={m.id}
              m={m}
              orgId={orgId}
              canDelete={editable && !busy}
              onDelete={() =>
                void act(() =>
                  apiRequest(`/donations/${d.id}/media/${m.id}`, {
                    method: 'DELETE',
                    activeOrganizationId: orgId,
                  }),
                )
              }
            />
          ))}
        </div>
      )}
    </Card>
  );
}
