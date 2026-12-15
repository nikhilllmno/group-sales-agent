-- Demo tenant renamed: ITC Grand Chola -> Wyndham Grand Chicago.
update public.gs_pms_inventory set hotel_id = 'wyndham_grand_chicago' where hotel_id = 'itc_grand_chola';
update public.gs_pms_holds     set hotel_id = 'wyndham_grand_chicago' where hotel_id = 'itc_grand_chola';
update public.gs_enquiries     set hotel_id = 'wyndham_grand_chicago' where hotel_id = 'itc_grand_chola';
