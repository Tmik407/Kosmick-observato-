-- CHAT X-5 / Supabase schema
-- Run once in Supabase Dashboard -> SQL Editor.
create table if not exists public.messages (
  id bigint generated always as identity primary key,
  room text not null check (room in ('obecny','novinky','technika')),
  user_id uuid not null references auth.users(id) on delete cascade,
  nickname text not null check (char_length(nickname) between 2 and 24),
  content text not null check (char_length(content) between 1 and 1000),
  created_at timestamptz not null default now()
);
create index if not exists messages_room_created_idx on public.messages(room, created_at desc);
alter table public.messages enable row level security;
drop policy if exists "Authenticated users can read room messages" on public.messages;
create policy "Authenticated users can read room messages"
  on public.messages for select to authenticated using (true);
drop policy if exists "Users can insert their own messages" on public.messages;
create policy "Users can insert their own messages"
  on public.messages for insert to authenticated
  with check (auth.uid() = user_id);
-- No client-side update/delete policy: sent messages are immutable in this first release.
grant select, insert on public.messages to authenticated;
grant usage, select on sequence public.messages_id_seq to authenticated;
-- Enable Realtime for the messages table (safe to run repeatedly).
do $$
begin
  if not exists (
    select 1 from pg_publication_tables
    where pubname = 'supabase_realtime'
      and schemaname = 'public'
      and tablename = 'messages'
  ) then
    alter publication supabase_realtime add table public.messages;
  end if;
end $$;
