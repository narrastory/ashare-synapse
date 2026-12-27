"""Evidence for internal gaps, price bands, return jumps, factors and disclosure timing."""
from deep import *
def gaps():
    temp('missing',"""with x as (select g.code,g.exchange,s.session_no+i num from gaps g join sessions s
        on s.exchange=g.exchange and s.date=g.prior_date,lateral range(1,sessions_absent+1) r(i))
        select code,x.exchange,s.date from x join sessions s on x.exchange=s.exchange and x.num=s.session_no""")
    table('gap_audit',"""with observations as (select m.*,case when m.date<h.valid_until then h.halted end halted
       from missing m asof left join status_history h on m.code=h.code and m.date>=h.valid_from),
       t as (select m.*,b.trade_status,b.volume bs_volume,q.traded ref_traded,q.date is not null in_reference,
       s.start_time::date as notice_start,v.volume as pack_volume,c.list_date,c.delist_date
       from observations m left join baostock_audit b using(code,date) left join trade_reference q using(code,date)
       join coverage c using(code) left join close_snapshot v using(code,date)
       left join suspensions s on s.code=m.code and m.date>=s.start_time::date
       and m.date<=coalesce(s.end_time::date,s.start_time::date) qualify row_number() over(
       partition by m.code,m.date order by s.start_time desc)=1)
       select * exclude(list_date,delist_date),case
         when date<list_date or date>=delist_date then 'listing_boundary'
         when ref_traded or bs_volume>0 or pack_volume>0 then 'trade_evidence_review'
         when halted=false and (trade_status=0 or notice_start is not null) then 'status_conflict'
         when halted or trade_status=0 or notice_start is not null then 'halt_evidence'
         when halted=false then 'not_halted_review'
         when in_reference or bs_volume=0 or pack_volume=0 then 'no_trade_seen'
         else 'unverified' end classification from t order by code,date""")
    check_zero("select abs((select sum(sessions_absent) from gaps)-(select count(*) from gap_audit))","incomplete gap audit")
    view('boundary_review',"""select code,exchange,name,list_date,first_date,last_date,delist_date,is_delisted,
      start_delay_days,starts_before_list from coverage where list_date<>first_date or
      (is_delisted and date_diff('day',last_date,delist_date)>7) or
      (not is_delisted and last_date<(select max(date) from daily))""")
def diagnostics():
    # Inter-day ratios are comparable even when absolute factor bases differ.
    temp('prev',"""select code,date,lag(date) over w prev_date,lag(close) over w prev_close,
      lag(adj_factor) over w prev_adj, row_number() over w seq
      from daily window w as (partition by code order by date)""")
    temp('qr',"""select code,date,factor/lag(factor) over(partition by code order by date) factor_ratio,
       upper_price,lower_price from trade_reference where traded""")
    temp('corporate',"""select code,ex_date as date,max(cash_per10) cash10,max(transfer_per10) transfer10,
      max(bonus_per10) bonus10,count(*) events from distributions where ex_date is not null group by 1,2""")
    table('factor_audit',"""with t as (select d.code,d.date,p.prev_date,p.prev_close,d.close,p.prev_adj,d.adj_factor,
        d.adj_factor/p.prev_adj as ratio,q.factor_ratio as ref_ratio,v.preclose,
        c.cash10,c.transfer10,c.bonus10,c.events,
        (p.prev_close-coalesce(c.cash10,0)/10)/(1+(coalesce(c.transfer10,0)+coalesce(c.bonus10,0))/10) as implied_preclose
        from daily d join prev p using(code,date) left join qr q using(code,date)
        left join corporate c using(code,date) left join close_snapshot v using(code,date)
        where d.adj_factor is null or abs(d.adj_factor/p.prev_adj-1)>.000001
        or abs(q.factor_ratio-1)>.00001 or c.events>0 or (v.preclose>0 and abs(p.prev_close-v.preclose)>.005))
        select *,coalesce(abs(ratio/ref_ratio-1)>.002,false) as factor_conflict,
        coalesce(events=1 and abs(prev_close/ratio-implied_preclose)>greatest(.021,prev_close*.002),false) as distribution_conflict,
        coalesce(preclose>0 and abs(prev_close/ratio-preclose)>greatest(.021,preclose*.002),false) as preclose_conflict
        from t order by code,date""")
    table('bar_alerts',"""with t as (select d.*,p.prev_date,p.prev_close,p.seq,c.list_date,
       d.close*d.adj_factor/(p.prev_close*p.prev_adj)-1 as adjusted_return,
       coalesce(q.upper_price,x.high_limit,z.high_limit) as upper_price,
       coalesce(q.lower_price,x.low_limit,z.low_limit) as lower_price,
       d.amount is null or d.volume=0 or d.adj_factor is null or d.date<c.list_date
          or d.amount>d.volume*d.high*1.15 or d.amount<d.volume*d.low*.85 as weak_bar,
       coalesce(a.factor_conflict or a.distribution_conflict or a.preclose_conflict,false) as factor_review,
       v.code is not null as ref_disagreement,coalesce(y.decision='mixed_scale',false) as unit_review
       from daily d join prev p using(code,date) join coverage c using(code)
       left join qr q using(code,date) left join daily_extras x using(code,date)
       left join (select * from spot_quotes where provider='qq') z using(code,date)
       left join factor_audit a using(code,date) left join quote_differences v using(code,date)
       left join cross_check y using(code,date)), u as (
       select *,coalesce(upper_price>lower_price and lower_price>0 and seq>5 and
           (high>upper_price+.011 or low<lower_price-.011),false) as band_review,
       coalesce(abs(adjusted_return)>.305 and seq>5,false) as jump_review from t)
       select * from u where weak_bar or factor_review or ref_disagreement or unit_review
          or band_review or jump_review order by code,date""")
    view('research_daily',"""select d.* from daily d anti join bar_alerts using(code,date)""")
    view('research_adjusted',"""select d.* from adjusted_daily d anti join bar_alerts using(code,date)""")
    view('historical_status',"""select d.code,d.date,n.new_name as last_observed_name,
        coalesce(case when d.date<h.valid_until then h.is_st end,v.is_st,
          case when a.code is not null then true end,
          case when p.feed_name is not null then contains(upper(p.feed_name),'ST') end) as is_st,
        case when d.date<h.valid_until then h.halted end as halted,
        v.is_st as valuation_st,case when d.date<h.valid_until then h.is_st end as archive_st,
        a.code is not null as quant_st_flag,p.feed_name
        from (select code,date from daily) d
        asof left join status_history h on d.code=h.code and d.date>=h.valid_from
        asof left join short_names n on d.code=n.code and d.date>=n.effective
        left join valuation v on d.code=v.code and d.date=v.date
        left join quant_st a on d.code=a.code and d.date=a.date
        left join close_snapshot p on d.code=p.code and d.date=p.date""")
    view('spot_disagreements',"""select s.date,s.code,s.provider,d.close,s.close as ref_close,
       d.volume,s.volume ref_volume,d.amount,s.amount ref_amount,
       greatest(abs(s.open-d.open),abs(s.high-d.high),abs(s.low-d.low),abs(s.close-d.close))>.005 as prices_differ
       from spot_quotes s join daily d using(code,date)
       where prices_differ or abs(s.volume-d.volume)>greatest(101,d.volume*.001)
         or abs(s.amount-d.amount)>greatest(10,d.amount*.001)""")
def validate():
    for sql,label in [
       ("select count(*) from daily where code is null or date is null or volume is null or not isfinite(amount) or not isfinite(adj_factor) or adj_factor<=0","invalid metrics"),
       ("select count(*) from daily where (adj_factor is null and (code<>'000515' or date not between '1993-07-05' and '1993-07-09')) or (date>'2016-08-25' and (volume<=0 or amount is null or amount<=0))","new nulls"),
       ("select count(*)-count(distinct(code,date)) from close_snapshot","repeated daily packet"),
       ("select count(*)-count(distinct(code,date,provider)) from spot_quotes","repeated quote"),
       ("select count(*)-count(distinct(code,date)) from bar_alerts","repeated alert"),
       ("select count(*) from daily d join code_changes c using(code) where d.trade_code<>if(d.date<c.effective_date,c.old_code,c.code)","historical code mismatch"),
       ("select count(*) from (select valid_until,lead(valid_from) over(partition by code order by valid_from) n from status_history) where valid_until>n","overlapping status"),
       ("select count(*) from (select valid_until,lead(valid_from) over(partition by code,level order by valid_from) n from industry_history) where valid_until>n","overlapping industry"),
       ("select count(*) from income_pit where available_from<=announce_date","income timing"),
       ("select count(*) from cleaning_changes where operation='insert' and not (volume>0 and amount>0 and adj_factor>0)","invalid addition"),
       ("select count(*) from (select code,date from close_snapshot where volume>0) anti join daily using(code,date)","missing daily bars"),
       ("select count(*) from daily d join close_snapshot v using(code,date) where greatest(abs(d.open-v.open),abs(d.high-v.high),abs(d.low-v.low),abs(d.close-v.close))>.005","pack price drift")
    ]:check_zero(sql,label)
    for tab,col in [('balance_items','notice_date'),('em_income','notice_date'),('em_balance','notice_date'),
                   ('em_cashflow','notice_date'),('financials','pub_date'),('fundamentals','pub_date')]:
        check_zero(f"select count(*) from {tab}_pit where available_from<={col}",'availability '+tab)
def reports():
    for name in ['gap_audit','bar_alerts','cleaning_changes','cross_check','quote_differences',
                 'boundary_review','spot_disagreements','factor_audit']:
        b.csv_out('from '+name+' order by 1,2',name+'.csv')
    counts={}
    for tab in ['cross_check','quote_differences','gap_audit','cleaning_changes','status_history','industry_history','name_history',
              'factor_audit','bar_alerts','close_snapshot','spot_quotes','spot_disagreements','quant_st','trade_reference']:
        counts[tab]=scalar('select count(*) from '+tab)
    for key,sql in {
        'changes':"select operation,count(*) from cleaning_changes group by 1",
        'gaps':"select classification,count(*) from gap_audit group by 1",
        'decisions':"select decision,count(*) from cross_check group by 1",
        'spot_latest':"select provider,count(*) from spot_quotes where date=(select max(date) from daily) group by 1"
    }.items():counts[key]=dict(run(sql).fetchall())
    for key,sql in {
        'research_daily':"select count(*) from research_daily",
        'pre_listing':"select count(*) from daily d join coverage using(code) where d.date<list_date",
        'amount_filled':"select count(*) from cleaning_changes where operation='update' and prior_amount is null and amount>0",
        'bad_vwap':"select count(*) from daily where amount>volume*high*1.15 or amount<volume*low*.85",
        'early_effective_income':"select count(*) from income where effective_date<announce_date",
        'late_starts':"select count(*) from coverage where first_date>list_date",
        'industry_conflicts':"select count(*) from industry_history where conflict",
        'status_conflicts':"select count(*) from status_history where conflict",
        'original_alerts_multiple_sources':"select count(*) from cross_check where prior_source is not null and sources>=2 and (d_m is null or d_v=0 or prior_factor is null or d_m>d_v*d_h*1.15 or d_m<d_v*d_l*.85)",
        'traded_reference':"select count(*) from trade_reference where traded",
        'source_overlap':"select count(*) from cross_check where prior_source is not null and sources>=2",
        'spot_price_disagreements':"select count(*) from spot_disagreements where prices_differ",
    }.items():counts[key]=scalar(sql)
    for col in ('weak_bar','factor_review','band_review','jump_review','unit_review','ref_disagreement'):
        counts[col]=scalar('select count(*) from bar_alerts where '+col)
    print(counts,flush=True)
    Path('reports/deep.json').write_text(json.dumps(counts,indent=2,default=str,ensure_ascii=False),encoding='utf8')
