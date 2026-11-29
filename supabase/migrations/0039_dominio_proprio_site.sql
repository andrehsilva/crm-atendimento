-- Issue #12: domínio próprio opcional exclusivo para o site promocional da clínica.
-- Quando preenchido em clinic_sites.secoes->>'dominio_proprio', garante que duas clínicas
-- não cadastrem o mesmo domínio e acelera a resolução por cabeçalho Host.

create unique index if not exists clinic_sites_dominio_unico_idx
  on clinic_sites (lower(secoes->>'dominio_proprio'))
  where coalesce(secoes->>'dominio_proprio', '') <> '';
