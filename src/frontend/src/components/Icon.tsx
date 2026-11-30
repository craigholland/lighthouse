type Name = 'beacon' | 'projects' | 'agents' | 'settings' | 'plus' | 'external' | 'chevron';

const paths: Record<Name, string> = {
  chevron: 'M9 5l7 7-7 7',
  beacon: 'M9 21h6M10 21l1-10h2l1 10M9 11h6M10 8V5h4v3M12 2v1M4 5l3 2M20 5l-3 2M3 10h4M21 10h-4',
  projects: 'M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10H3Z',
  agents: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M16 3a4 4 0 0 1 0 8M22 21v-2a4 4 0 0 0-3-3.87M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M9 3h6l1 3 3 1 2 5-2 5-3 1-1 3H9l-1-3-3-1-2-5 2-5 3-1Z',
  plus: 'M12 5v14M5 12h14',
  external: 'M14 3h7v7M21 3l-9 9M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-5',
};

export function Icon({ name, className = '' }: { name: Name; className?: string }) {
  return <svg className={className} width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}
