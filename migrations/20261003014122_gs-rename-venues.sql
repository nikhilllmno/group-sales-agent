-- Demo venues renamed for Wyndham Grand Chicago (PMS atomic space codes).
update public.gs_pms_inventory set resource_id = case resource_id
  when 'RJ1' then 'GB1' when 'RJ2' then 'GB2' when 'RJ3' then 'GB3'
  when 'RN1' then 'RV1' when 'RN2' then 'RV2' when 'KAV' then 'LKS' when 'LAWN' then 'TER'
  else resource_id end
where kind = 'space';
update public.gs_pms_holds set resource_id = case resource_id
  when 'RJ1' then 'GB1' when 'RJ2' then 'GB2' when 'RJ3' then 'GB3'
  when 'RN1' then 'RV1' when 'RN2' then 'RV2' when 'KAV' then 'LKS' when 'LAWN' then 'TER'
  else resource_id end
where kind = 'space';
