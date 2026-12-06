import {
  useId,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react';

const control =
  'mt-1.5 block w-full rounded-lg border bg-white px-3 py-2.5 text-[15px] text-ink outline-none transition-colors placeholder:text-ink-soft/60 focus:border-turmeric focus:ring-2 focus:ring-turmeric/25 disabled:bg-paper-deep';

interface Wrap {
  label: string;
  required?: boolean;
  error?: string;
  hint?: ReactNode;
  className?: string;
}

function Frame({
  id,
  label,
  required,
  error,
  hint,
  className = '',
  children,
}: Wrap & { id: string; children: ReactNode }) {
  return (
    <div className={className}>
      <label htmlFor={id} className="text-sm font-medium text-ink">
        {label}
        {required && (
          <span className="ml-0.5 text-chili" aria-hidden>
            *
          </span>
        )}
      </label>
      {children}
      {error ? (
        <p id={`${id}-err`} className="mt-1 text-sm text-chili" role="alert">
          {error}
        </p>
      ) : (
        hint && (
          <p id={`${id}-hint`} className="mt-1 text-xs text-ink-soft">
            {hint}
          </p>
        )
      )}
    </div>
  );
}

function aria(id: string, error?: string, hint?: ReactNode) {
  return {
    'aria-invalid': !!error,
    'aria-describedby': error ? `${id}-err` : hint ? `${id}-hint` : undefined,
  };
}

export function TextField({
  label,
  required,
  error,
  hint,
  className,
  ...rest
}: Wrap & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <Frame id={id} {...{ label, required, error, hint, className }}>
      <input
        id={id}
        required={required}
        className={`${control} ${error ? 'border-chili' : 'border-line'}`}
        {...aria(id, error, hint)}
        {...rest}
      />
    </Frame>
  );
}

export function TextAreaField({
  label,
  required,
  error,
  hint,
  className,
  ...rest
}: Wrap & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId();
  return (
    <Frame id={id} {...{ label, required, error, hint, className }}>
      <textarea
        id={id}
        required={required}
        rows={4}
        className={`${control} ${error ? 'border-chili' : 'border-line'}`}
        {...aria(id, error, hint)}
        {...rest}
      />
    </Frame>
  );
}

export function SelectField({
  label,
  required,
  error,
  hint,
  className,
  children,
  ...rest
}: Wrap & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId();
  return (
    <Frame id={id} {...{ label, required, error, hint, className }}>
      <select
        id={id}
        required={required}
        className={`${control} ${error ? 'border-chili' : 'border-line'}`}
        {...aria(id, error, hint)}
        {...rest}
      >
        {children}
      </select>
    </Frame>
  );
}
