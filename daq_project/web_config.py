# -*- coding: utf-8 -*-
"""Flask Web 配置服务"""
import json
import os
import csv
import re
from datetime import datetime
from pathlib import Path
from flask import Flask, request, jsonify, render_template_string

from config import load_config, save_config, default_channel_config, ADC_RANGE_OPTIONS, CONFIG_FILE

app = Flask(__name__)

# 全局数据引用 (由 main.py 注入)
shared_state = {
    "config": None,
    "latest_voltages": [],
    "latest_gps": {},
    "latest_obd": [],
    "storage_dir": "",
    "adc_online": False,
    "obd_online": False,
    "obd_enabled": False,
    "obd_protocol": "",
}

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DAQ 数据采集配置</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f5f7fa;padding:12px}
h2{font-size:18px;margin:16px 0 8px;color:#333}
.card{background:#fff;border-radius:10px;padding:14px;margin-bottom:10px;box-shadow:0 1px 4px rgba(0,0,0,.06)}
.card h3{font-size:15px;margin-bottom:10px;color:#764ba2}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:6px}
.row label{font-size:13px;color:#666;min-width:60px}
.row input,.row select{flex:1;min-width:100px;padding:7px 10px;border:2px solid #e0e0e0;border-radius:6px;font-size:13px}
.row input:focus,.row select:focus{border-color:#667eea;outline:none}
.btn{display:inline-block;padding:8px 18px;border:none;border-radius:6px;font-size:13px;cursor:pointer;color:#fff;margin:6px 4px 0 0}
.btn-primary{background:#667eea}
.btn-danger{background:#e74c3c}
.btn-green{background:#27ae60}
.btn-sm{padding:4px 10px;font-size:12px}
.smart-box{position:relative;margin-bottom:10px}
.smart-box textarea{width:100%;padding:8px 10px;border:2px dashed #ccc;border-radius:6px;font-size:12px;resize:vertical;min-height:36px;background:#fafafa;color:#888}
.smart-box textarea:focus{border-color:#667eea;background:#fff;color:#333}
.smart-box .hint{position:absolute;right:8px;top:8px;font-size:11px;color:#aaa;pointer-events:none}
.smart-box .match{font-size:11px;color:#27ae60;margin-top:2px;display:none}
.gauge{display:inline-block;min-width:100px;margin:0 12px 8px 0}
.gauge .label{font-size:12px;color:#999}
.gauge .value{font-size:28px;font-weight:700;color:#764ba2}
.gauge .unit{font-size:13px;color:#aaa}
.bar-wrap{background:#eee;border-radius:4px;height:10px;overflow:hidden;flex:1;min-width:40px}
.bar-fill{height:100%;border-radius:4px;transition:width .5s}
.bar-fill.good{background:#27ae60}
.bar-fill.warn{background:#f39c12}
.bar-fill.danger{background:#e74c3c}
.bar-fill.info{background:#667eea}
.status-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.status-chip{display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;color:#fff}
.chip-ok{background:#27ae60}.chip-warn{background:#f39c12}.chip-err{background:#e74c3c}
.history-row{display:flex;gap:8px;align-items:center;padding:4px 0;border-bottom:1px solid #f0f0f0;font-size:11px}
.history-row .time{min-width:68px;color:#999}
.history-row .brief{flex:1;color:#555;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tabs{display:flex;gap:0;margin-bottom:0}
.tab{padding:10px 18px;border:none;background:#e8e8e8;font-size:13px;cursor:pointer;border-radius:8px 8px 0 0}
.tab.active{background:#667eea;color:#fff}
.tab-content{display:none}
.tab-content.active{display:block}
.topbar{background:linear-gradient(135deg,#667eea,#764ba2);color:#fff;padding:16px;border-radius:10px;text-align:center;margin-bottom:12px}
.topbar h1{font-size:22px}
.topbar p{font-size:13px;opacity:.85;margin-top:4px}
.channel-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px}
.ch-card{background:#fff;border:1px solid #eef0f4;border-radius:12px;padding:14px;box-shadow:0 2px 10px rgba(0,0,0,.05);transition:box-shadow .2s}
.ch-card:hover{box-shadow:0 4px 16px rgba(0,0,0,.09)}
.ch-head{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px}
.ch-name{font-size:14px;font-weight:600;color:#333}
.ch-raw{font-size:11px;color:#aaa}
.ch-value{font-size:32px;font-weight:700;color:#667eea;line-height:1;margin:4px 0 10px}
.ch-unit{font-size:14px;color:#999;margin-left:4px;font-weight:500}
.chart{width:100%;height:70px;display:block}
.unconfig{font-size:12px;color:#999;margin-top:12px;padding:8px 12px;background:#f7f8fa;border-radius:8px}
.empty{color:#999;font-size:13px;padding:24px;text-align:center}
.offline{color:#c0392b;font-weight:600;font-size:13px;padding:24px;text-align:center}
</style>
</head>
<body>
<div class="topbar">
  <h1>&#x1F4CA; 数据采集系统</h1>
  <p>通道配置 · 实时监测 · 邮件推送</p>
</div>

<div class="tabs">
  <button class="tab active" onclick="showTab('live')">实时数据</button>
  <button class="tab" onclick="showTab('config')">通道配置</button>
  <button class="tab" onclick="showTab('email')">邮件设置</button>
  <button class="tab" onclick="showTab('logs')">系统日志</button>
</div>

<div id="tab-live" class="tab-content active">
  <div class="card">
    <h3>&#x1F4CD; 实时电压 / GPS</h3>
    <div id="live-data">
      <p style="color:#999;font-size:13px">加载中...</p>
    </div>
  </div>
</div>

<div id="tab-config" class="tab-content">
  <div class="card">
    <h3>&#x2699; 通道配置</h3>
    <div id="ch-configs"></div>
    <button class="btn btn-green" onclick="saveAllChannels()">&#x1F4BE; 保存全部通道配置</button>
  </div>
  <div class="card">
    <h3>&#x1F697; OBD 告警阈值</h3>
    <p style="font-size:12px;color:#999;margin-bottom:8px">留空=不告警；仅在 OBD 在线时判定，超限发邮件(同一项60秒内只发一次)。</p>
    <div id="obd-alarms"><p style="color:#999;font-size:13px">加载中...</p></div>
    <button class="btn btn-green" onclick="saveObdAlarms()">&#x1F4BE; 保存 OBD 告警</button>
  </div>
</div>

<div id="tab-email" class="tab-content">
  <div class="card">
    <h3>&#x2709; 邮件配置</h3>
    <div class="row"><label>启用</label><select id="email-enabled"><option value="0">关闭</option><option value="1">开启</option></select></div>
    <div class="row"><label>SMTP</label><input id="email-smtp" placeholder="smtp.qq.com"></div>
    <div class="row"><label>端口</label><input id="email-port" value="465"></div>
    <div class="row"><label>发件邮箱</label><input id="email-sender" placeholder="xxx@qq.com"></div>
    <div class="row"><label>授权码</label><input id="email-pwd" type="password" placeholder="SMTP授权码"></div>
    <div class="row"><label>收件邮箱</label><input id="email-receivers" placeholder="a@qq.com,b@qq.com"></div>
    <div class="row"><label>推送间隔(分)</label><input id="email-interval" value="60"></div>
    <button class="btn btn-green" onclick="saveEmail()">&#x1F4BE; 保存邮件配置</button>
    <button class="btn btn-primary" onclick="sendTestEmail()">&#x1F4E7; 发送测试邮件</button>
    <span id="email-test-result" style="font-size:12px;color:#666;margin-left:8px"></span>
  </div>
</div>

<div id="tab-logs" class="tab-content">
  <div class="card" id="status-dashboard">
    <h3>&#x1F4CA; 运行仪表盘 <span style="font-size:11px;font-weight:400;color:#999;float:right" id="status-time">--</span></h3>
    <div class="status-grid">
      <div class="card" style="margin:0">
        <h3 style="font-size:13px;margin:0 0 6px">&#x1F321; CPU</h3>
        <div style="display:flex;align-items:center;gap:8px">
          <span style="font-size:22px;font-weight:700;color:#e74c3c" id="s-cpu">--</span><span>°C</span>
        </div>
      </div>
      <div class="card" style="margin:0">
        <h3 style="font-size:13px;margin:0 0 6px">&#x1F4BE; 磁盘</h3>
        <div style="display:flex;align-items:center;gap:8px">
          <span style="font-size:22px;font-weight:700;color:#667eea" id="s-disk">--</span><span>G可用</span>
        </div>
      </div>
      <div class="card" style="margin:0">
        <h3 style="font-size:13px;margin:0 0 6px">&#x1F9E0; 内存</h3>
        <div class="bar-wrap"><div class="bar-fill info" id="s-mem-bar" style="width:0%"></div></div>
        <div style="font-size:12px;color:#666;margin-top:4px" id="s-mem">--%</div>
      </div>
      <div class="card" style="margin:0">
        <h3 style="font-size:13px;margin:0 0 6px">&#x1F4E1; GPS</h3>
        <div style="font-size:11px;color:#555" id="s-gps">未定位</div>
        <span class="status-chip" id="s-gps-chip" style="margin-top:4px">--</span>
      </div>
      <div class="card" style="margin:0">
        <h3 style="font-size:13px;margin:0 0 6px">&#x26A1; ADC 通道</h3>
        <div id="s-adc-bars"></div>
        <div style="font-size:11px;color:#999;margin-top:4px" id="s-adc-range">--</div>
      </div>
      <div class="card" style="margin:0">
        <h3 style="font-size:13px;margin:0 0 6px">&#x23F1; 采集 & 邮件</h3>
        <div style="font-size:12px" id="s-coll">--</div>
        <span class="status-chip" id="s-email-chip" style="margin-top:4px">--</span>
      </div>
    </div>
    <button class="btn btn-sm" style="background:#999;margin-top:8px" onclick="loadStatus()">&#x1F504; 刷新</button>
  </div>
  <div class="card" style="margin-top:10px">
    <h3>&#x1F4C4; 历史状态 <span style="font-size:11px;color:#999">(最近30条, 每30s一条)</span></h3>
    <div id="status-history"><p style="color:#999;font-size:13px">加载中...</p></div>
  </div>
  <div class="card" style="margin-top:10px">
    <h3>&#x1F4BE; 原始数据下载 <span style="font-size:11px;font-weight:400;color:#999">(采集全量, 每0.1s一条)</span>
      <button class="btn btn-green btn-sm" style="margin-left:10px" onclick="exportZip()">&#x1F4E6; 打包下载全部 (ZIP)</button>
    </h3>
    <p style="font-size:11px;color:#999;margin-bottom:6px">daq_*.csv 为采集原始数据：每 0.1 秒一行 (10Hz)，含 10 通道电压 + GPS，逐点落盘无遗漏，可按日下载或全部打包。</p>
    <div id="data-files"><p style="color:#999;font-size:13px">加载中...</p></div>
  </div>
  <div class="card" style="margin-top:10px">
     <h3>&#x1F4E5; 系统日志下载 <button class="btn btn-danger btn-sm" style="margin-left:10px" onclick="clearLogs()">&#x1F5D1; 清空全部日志</button></h3>
     <div id="log-files"></div>
   </div>
</div>

<script>
var channelConfigs={};
var obdPids=[];

function showTab(id){
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(t=>t.classList.remove('active'));
  document.querySelector('.tab[onclick*="'+id+'"]').classList.add('active');
  document.getElementById('tab-'+id).classList.add('active');
  if(id=='config'){loadChannels();loadObdAlarms();}
  if(id=='email')loadEmail();
  if(id=='logs')loadLogs();
}

function loadChannels(){
  fetch('/api/channels').then(r=>r.json()).then(cfg=>{
    channelConfigs=cfg;
    var h='';
    for(var i=0;i<10;i++){
      var c=channelConfigs[i]||{name:'',sensor_type:'voltage',adc_range:'0-5V',sensor_v_min:0,sensor_v_max:5,sensor_display_min:0,sensor_display_max:100,unit:'V',rate_hz:10,enabled:true,alarm_low:'',alarm_high:''};
      h+='<div class="card"><h3>通道 '+i+'</h3>';
      h+='<div class="smart-box"><textarea id="ch'+i+'_smart" placeholder="粘贴传感器参数，自动识别换算关系&#10;例: 0-5V 对应 0-100℃  或  4-20mA → 0-1.6MPa&#10;或直接写: 0~10v = 0~200度" oninput="parseSmartPaste('+i+')" onpaste="setTimeout(function(){parseSmartPaste('+i+')},100)"></textarea><span class="hint">智能识别</span><span class="match" id="ch'+i+'_match"></span></div>';
      h+='<div class="row"><label>名称</label><input id="ch'+i+'_name" value="'+esc(c.name)+'" placeholder="热电偶1"></div>';
      h+='<div class="row"><label>传感器</label><select id="ch'+i+'_type"><option value="voltage" '+(c.sensor_type=='voltage'?'selected':'')+'>电压型</option></select></div>';
      h+='<div class="row"><label>量程</label><select id="ch'+i+'_range"><option value="0-5V" '+(c.adc_range=='0-5V'?'selected':'')+'>0-5V</option><option value="0-10V" '+(c.adc_range=='0-10V'?'selected':'')+'>0-10V</option><option value="±5V" '+(c.adc_range=='±5V'?'selected':'')+'>±5V</option></select></div>';
      h+='<div class="row"><label>传感器Vmin</label><input id="ch'+i+'_svmin" type="number" step="any" value="'+c.sensor_v_min+'"></div>';
      h+='<div class="row"><label>传感器Vmax</label><input id="ch'+i+'_svmax" type="number" step="any" value="'+c.sensor_v_max+'"></div>';
      h+='<div class="row"><label>显示Min</label><input id="ch'+i+'_dmin" type="number" step="any" value="'+c.sensor_display_min+'"></div>';
      h+='<div class="row"><label>显示Max</label><input id="ch'+i+'_dmax" type="number" step="any" value="'+c.sensor_display_max+'"></div>';
      h+='<div class="row"><label>单位</label><input id="ch'+i+'_unit" value="'+esc(c.unit||'V')+'" placeholder="℃"></div>';
      h+='<div class="row"><label>频率Hz</label><input id="ch'+i+'_rate" type="number" value="'+c.rate_hz+'"></div>';
      h+='<div class="row"><label>告警低</label><input id="ch'+i+'_alow" type="number" step="any" value="'+(c.alarm_low||'')+'" placeholder="无"></div>';
      h+='<div class="row"><label>告警高</label><input id="ch'+i+'_ahigh" type="number" step="any" value="'+(c.alarm_high||'')+'" placeholder="无"></div>';
      h+='</div>';
    }
    document.getElementById('ch-configs').innerHTML=h;
  });
}

function saveAllChannels(){
  var cfg={};
  for(var i=0;i<10;i++){
    var name=gid('ch'+i+'_name').value.trim();
    if(!name)continue;
    cfg[i]={
      name:name,
      sensor_type:gid('ch'+i+'_type').value,
      adc_range:gid('ch'+i+'_range').value,
      sensor_v_min:parseFloat(gid('ch'+i+'_svmin').value)||0,
      sensor_v_max:parseFloat(gid('ch'+i+'_svmax').value)||5,
      sensor_display_min:parseFloat(gid('ch'+i+'_dmin').value)||0,
      sensor_display_max:parseFloat(gid('ch'+i+'_dmax').value)||100,
      unit:gid('ch'+i+'_unit').value||'V',
      rate_hz:parseInt(gid('ch'+i+'_rate').value)||10,
      enabled:true,
      alarm_low:gid('ch'+i+'_alow').value?parseFloat(gid('ch'+i+'_alow').value):null,
      alarm_high:gid('ch'+i+'_ahigh').value?parseFloat(gid('ch'+i+'_ahigh').value):null
    };
  }
  fetch('/api/channels',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(cfg)}).then(r=>r.json()).then(d=>{
    alert(d.ok?'配置已保存':'保存失败: '+d.error);
    channelConfigs=cfg;
  });
}

function loadObdAlarms(){
  fetch('/api/obd_alarms').then(r=>r.json()).then(d=>{
    obdPids=d.pids||[];
    var al=d.alarms||{};
    if(!obdPids.length){document.getElementById('obd-alarms').innerHTML='<p style="color:#999;font-size:13px">OBD 未启用或不可用</p>';return;}
    var h='';
    for(var i=0;i<obdPids.length;i++){
      var p=obdPids[i],a=al[p.key]||{};
      h+='<div class="row"><label style="min-width:110px">'+esc(p.name)+(p.unit?(' <span style="color:#aaa">'+esc(p.unit)+'</span>'):'')+'</label>';
      h+='<span style="font-size:12px;color:#999">低</span><input id="oba_'+p.key+'_lo" type="number" step="any" value="'+(a.low!=null?a.low:'')+'" placeholder="无" style="max-width:90px">';
      h+='<span style="font-size:12px;color:#999;margin-left:6px">高</span><input id="oba_'+p.key+'_hi" type="number" step="any" value="'+(a.high!=null?a.high:'')+'" placeholder="无" style="max-width:90px"></div>';
    }
    document.getElementById('obd-alarms').innerHTML=h;
  });
}

function saveObdAlarms(){
  var out={};
  for(var i=0;i<obdPids.length;i++){
    var k=obdPids[i].key;
    var lo=gid('oba_'+k+'_lo').value,hi=gid('oba_'+k+'_hi').value;
    var o={};
    if(lo!=='')o.low=parseFloat(lo);
    if(hi!=='')o.high=parseFloat(hi);
    if(Object.keys(o).length)out[k]=o;
  }
  fetch('/api/obd_alarms',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(out)}).then(r=>r.json()).then(d=>{
    alert(d.ok?'OBD 告警已保存':'保存失败: '+(d.error||''));
  });
}

function loadEmail(){
  fetch('/api/email').then(r=>r.json()).then(c=>{
    gid('email-enabled').value=c.enabled?'1':'0';
    gid('email-smtp').value=c.smtp_server||'';
    gid('email-port').value=c.smtp_port||'465';
    gid('email-sender').value=c.sender||'';
    gid('email-pwd').value='';  // 不回填密钥, 服务端不返回明文
    gid('email-pwd').placeholder=c.password_set?'已设置 (留空则不修改)':'SMTP授权码';
    gid('email-receivers').value=(c.receivers||[]).join(',');
    gid('email-interval').value=c.report_interval_minutes||60;
  });
}

function saveEmail(){
  var _p={enabled:gid('email-enabled').value=='1',
    smtp_server:gid('email-smtp').value,
    smtp_port:parseInt(gid('email-port').value)||465,
    sender:gid('email-sender').value,
    receivers:gid('email-receivers').value.split(',').map(s=>s.trim()).filter(s=>s),
    report_interval_minutes:parseInt(gid('email-interval').value)||60};
  var _pw=gid('email-pwd').value;
  if(_pw)_p.password=_pw;   // 留空则不修改已存密钥
  fetch('/api/email',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(_p)}).then(r=>r.json()).then(d=>{
    alert(d.ok?'邮件配置已保存':'保存失败: '+d.error);
  });
}

function sendTestEmail(){
  var btn=event.target||document.querySelector('[onclick="sendTestEmail()"]');
  var res=gid('email-test-result');
  if(btn){btn.disabled=true;btn.textContent='发送中...';}
  res.textContent='';
  fetch('/api/email/test',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
    smtp_server:gid('email-smtp').value,
    smtp_port:parseInt(gid('email-port').value)||465,
    sender:gid('email-sender').value,
    password:gid('email-pwd').value,   // 留空时服务端回退用已存密钥
    receivers:gid('email-receivers').value.split(',').map(s=>s.trim()).filter(s=>s)
  })}).then(r=>r.json()).then(d=>{
    if(btn){btn.disabled=false;btn.textContent='\uD83D\uDCE7 发送测试邮件';}
    if(d.ok){
      res.textContent='✅ '+d.msg;
      res.style.color='#27ae60';
    }else{
      res.textContent='❌ '+(d.error||'发送失败');
      res.style.color='#e74c3c';
    }
  }).catch(e=>{
    if(btn){btn.disabled=false;btn.textContent='\uD83D\uDCE7 发送测试邮件';}
    res.textContent='❌ 请求失败: '+e;
    res.style.color='#e74c3c';
  });
}

var chartHistory={};
var HISTORY_MAX=60;

function renderChart(data){
  var w=280,h=70,pad=4;
  if(!data||data.length<2)return '<svg class="chart" viewBox="0 0 '+w+' '+h+'"></svg>';
  var min=Math.min.apply(null,data),max=Math.max.apply(null,data);
  if(max-min<0.001){max=min+0.001;}
  var n=data.length-1;
  var pts='';
  for(var i=0;i<data.length;i++){
    var x=pad+(w-pad*2)*i/n;
    var y=h-pad-(h-pad*2)*(data[i]-min)/(max-min);
    pts+=(i?' ':'')+x.toFixed(1)+','+y.toFixed(1);
  }
  var gradId='grad'+Math.floor(Math.random()*1e6);
  var svg='<svg class="chart" viewBox="0 0 '+w+' '+h+'" preserveAspectRatio="none">';
  svg+='<defs><linearGradient id="'+gradId+'" x1="0" y1="0" x2="0" y2="1">';
  svg+='<stop offset="0%" stop-color="#667eea" stop-opacity="0.25"/>';
  svg+='<stop offset="100%" stop-color="#667eea" stop-opacity="0"/></linearGradient></defs>';
  svg+='<polygon points="'+pts+' '+w+','+h+' '+pad+','+h+'" fill="url(#'+gradId+')"/>';
  svg+='<polyline points="'+pts+'" fill="none" stroke="#667eea" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>';
  svg+='</svg>';
  return svg;
}

function refreshLive(){
  fetch('/api/live').then(r=>r.json()).then(d=>{
    var h='';
    if(!d.adc_online){
      h='<div class="offline">&#x26A0; ADC 离线 (读取失败/板未连接)</div>';
    }else{
      var chans=d.channels||[];
      var configured=chans.filter(function(c){return c.configured;});
      var unconfigured=chans.filter(function(c){return !c.configured;});
      if(configured.length===0){
        h='<div class="empty">还没有配置通道，请到「通道配置」页添加传感器</div>';
      }else{
        h+='<div class="channel-grid">';
        for(var i=0;i<configured.length;i++){
          var c=configured[i];
          if(!chartHistory[c.ch])chartHistory[c.ch]=[];
          chartHistory[c.ch].push(c.value);
          if(chartHistory[c.ch].length>HISTORY_MAX)chartHistory[c.ch].shift();
          h+='<div class="ch-card">';
          h+='<div class="ch-head"><span class="ch-name">'+esc(c.name)+'</span><span class="ch-raw">原始 '+c.voltage.toFixed(3)+'V</span></div>';
          h+='<div class="ch-value">'+(c.value||0).toFixed(3)+'<span class="ch-unit">'+esc(c.unit)+'</span></div>';
          h+=renderChart(chartHistory[c.ch]);
          h+='</div>';
        }
        h+='</div>';
      }
      if(unconfigured.length>0){
        var names=unconfigured.map(function(c){return 'CH'+c.ch;}).join('、');
        h+='<div class="unconfig">未配置通道：'+names+'（到「通道配置」页添加）</div>';
      }
      if(d.gps&&d.gps.latitude){
        h+='<div class="channel-grid" style="margin-top:12px">';
        h+='<div class="ch-card"><div class="ch-head"><span class="ch-name">GPS 纬度</span></div><div class="ch-value">'+d.gps.latitude.toFixed(6)+'<span class="ch-unit">°</span></div></div>';
        h+='<div class="ch-card"><div class="ch-head"><span class="ch-name">GPS 经度</span></div><div class="ch-value">'+d.gps.longitude.toFixed(6)+'<span class="ch-unit">°</span></div></div>';
        h+='<div class="ch-card"><div class="ch-head"><span class="ch-name">速度</span></div><div class="ch-value">'+d.gps.speed_kmh.toFixed(1)+'<span class="ch-unit">km/h</span></div></div>';
        h+='</div>';
      }
    }
    if(d.obd&&d.obd.length&&d.obd_online){
      h+='<div class="card" style="margin-top:12px;padding:12px 0 0;box-shadow:none;border-top:1px dashed #e0e0e0">';
      h+='<h3 style="margin:0 0 10px">&#x1F697; OBD 车辆数据';
      if(d.obd_protocol){h+=' <span style="font-size:11px;font-weight:400;color:#999">['+esc(d.obd_protocol)+']</span>';}
      h+='</h3>';
      h+='<div class="channel-grid">';
      for(var k=0;k<d.obd.length;k++){
        var o=d.obd[k];
        var vstyle='';
        if(o.key==='dtc_codes'&&o.value!=='无'){vstyle='color:#e74c3c';}
        if(o.key==='engine_status'){vstyle=(o.value==='运行')?'color:#27ae60':'color:#999';}
        h+='<div class="ch-card"><div class="ch-head"><span class="ch-name">'+esc(o.name)+'</span></div>';
        h+='<div class="ch-value" style="'+vstyle+'">'+esc(String(o.value))+'<span class="ch-unit">'+esc(o.unit)+'</span></div></div>';
      }
      h+='</div></div>';
    }else if(d.obd_enabled&&!d.obd_online){
      h+='<div class="unconfig" style="margin-top:12px">&#x1F697; OBD 已启用但暂无数据 (can0 无应答, 检查点火/PCAN 连接)</div>';
    }
    gid('live-data').innerHTML=h;
  });
}

function parseSmartPaste(ch){
  var raw=gid('ch'+ch+'_smart').value.trim();
  var el=gid('ch'+ch+'_match');
  if(!raw){el.style.display='none';return;}
  // 提取所有 "数字~数字" 或 "数字-数字" 对 (允许小数点、负号)
  var pairs=[];
  var re=/[-]?\d+\.?\d*\s*[～~\-—]\s*[-]?\d+\.?\d*/g;
  var m;
  while((m=re.exec(raw))!==null){
    var seg=m[0];
    var sep=seg.match(/[～~\-—]/)[0];
    var parts=seg.split(/[～~\-—]/);
    pairs.push([parseFloat(parts[0]),parseFloat(parts[1])]);
  }
  if(pairs.length<2){el.style.display='none';return;}
  // 第一对 = Vmin~Vmax, 第二对 = DisplayMin~DisplayMax
  var vmin=pairs[0][0], vmax=pairs[0][1];
  var dmin=pairs[1][0], dmax=pairs[1][1];
  // 直觉: 电压范围通常在0-10V, 若第一对数值更大则交换
  if(Math.abs(vmax-vmin)>20||Math.abs(dmax-dmin)>20){
    // 可能顺序反了, 试试哪对更像电压
    if(Math.abs(vmax-vmin)<=10&&Math.abs(dmax-dmin)<=10){
      // 无法判断, 保持原样
    }else if(Math.abs(vmax-vmin)>10){
      // 第一对跨度大, 交换
      var t1=vmin,t2=vmax;vmin=dmin;vmax=dmax;dmin=t1;dmax=t2;
    }
  }
  // 填入字段
  gid('ch'+ch+'_svmin').value=vmin;
  gid('ch'+ch+'_svmax').value=vmax;
  gid('ch'+ch+'_dmin').value=dmin;
  gid('ch'+ch+'_dmax').value=dmax;
  // 尝试提取单位
  var unitPart=raw.substring(raw.lastIndexOf(String(dmax))+String(dmax).length);
  var unitMatch=unitPart.match(/[^\d\s.,，。、～~\-—=→>]+/);
  if(unitMatch){
    var u=unitMatch[0].replace(/[：:]/g,'').trim().slice(0,6);
    if(u&&!/^(v|V|伏|对应|转换|换算|显示)/.test(u))gid('ch'+ch+'_unit').value=u;
  }
  // 尝试从第一对后面提取名称
  var namePart=raw.substring(0,raw.indexOf(String(vmin)));
  var nameMatch=namePart.match(/[^\d\s.,，。、～~\-—=→>]{1,20}$/);
  if(nameMatch&&!gid('ch'+ch+'_name').value){
    var nm=nameMatch[0].replace(/[：:]/g,'').trim();
    if(nm&&nm.length>0&&nm.length<20)gid('ch'+ch+'_name').value=nm;
  }
  el.style.display='block';
  el.textContent='\u2705 已识别: '+vmin+'~'+vmax+'V \u2192 '+dmin+'~'+dmax+(gid('ch'+ch+'_unit').value||'');
}

function loadLogs(){
  loadStatus();
  loadLogFiles();
  loadDataFiles();
}

function loadStatus(){
  fetch('/api/logs/status?count=30').then(r=>r.json()).then(d=>{
    var lines=d.status_lines||[];
    // 仪表盘: 最新一条
    var last=lines[lines.length-1];
    if(last){
      gid('status-time').textContent=last.time||'';
      gid('s-cpu').textContent=last.cpu_temp!=null?last.cpu_temp:'--';
      gid('s-disk').textContent=last.disk_free!=null?last.disk_free.toFixed(1):'--';
      // 内存 bar
      var mp=last.mem_pct||0;
      gid('s-mem').textContent=mp+'%';
      var mbar=gid('s-mem-bar');
      mbar.style.width=mp+'%';
      mbar.className='bar-fill '+(mp<50?'good':mp<80?'warn':'danger');
      // GPS
      if(last.gps_lat!=null){
        gid('s-gps').textContent=last.gps_lat.toFixed(5)+', '+last.gps_lon.toFixed(5);
        var gc=gid('s-gps-chip');
        var fix=last.gps_fix||0;
        gc.textContent='sat='+(last.gps_sat||0)+(fix>=1?' 已定位':' 未定位');
        gc.className='status-chip '+(fix>=1?'chip-ok':'chip-warn');
      }else{
        gid('s-gps').textContent='未定位';
        var gc2=gid('s-gps-chip');gc2.textContent='无信号';gc2.className='status-chip chip-err';
      }
      // ADC bars
      var chs=last.adc_channels||[];
      var bh='';
      for(var i=0;i<chs.length;i++){
        var v=chs[i].v;
        var pct=Math.min(100,Math.max(0,(v/5)*100));
        var cls=pct>90?'danger':pct>70?'warn':'good';
        bh+='<div style="display:flex;align-items:center;gap:4px;margin:2px 0">';
        bh+='<span style="font-size:10px;min-width:22px;color:#999">ch'+chs[i].ch+'</span>';
        bh+='<div class="bar-wrap"><div class="bar-fill '+cls+'" style="width:'+pct+'%"></div></div>';
        bh+='<span style="font-size:10px;min-width:32px">'+v.toFixed(2)+'V</span></div>';
      }
      gid('s-adc-bars').innerHTML=bh;
      if(last.adc_min!=null){
        gid('s-adc-range').textContent='min='+last.adc_min.toFixed(3)+'V  max='+last.adc_max.toFixed(3)+'V';
      }
      // 采集
      if(last.coll_rate!=null){
        gid('s-coll').innerHTML=last.coll_points+'点/30s <b>'+last.coll_rate.toFixed(1)+'Hz</b> '+
          (last.coll_ok?'<span class="status-chip chip-ok">达标</span>':'<span class="status-chip chip-warn">偏低</span>');
      }
      // 邮件
      var ec=gid('s-email-chip');
      ec.textContent=last.email_status||'--';
      ec.className='status-chip '+(/已发送|成功/.test(last.email_status||'')?'chip-ok':
        /失败|错误/.test(last.email_status||'')?'chip-err':'chip-warn');
    }
    // 历史列表
    var h='';
    for(var i=lines.length-1;i>=0;i--){
      var s=lines[i];
      var brief='';
      if(s.cpu_temp!=null)brief+='CPU:'+s.cpu_temp+'°C ';
      if(s.mem_pct!=null)brief+='Mem:'+s.mem_pct+'% ';
      if(s.coll_rate!=null)brief+='采集:'+s.coll_rate.toFixed(1)+'Hz ';
      if(s.adc_min!=null)brief+='ADC:'+s.adc_min.toFixed(2)+'~'+s.adc_max.toFixed(2)+'V ';
      if(s.obd_text)brief+='OBD:'+s.obd_text+' ';
      if(s.email_status)brief+=s.email_status;
      h+='<div class="history-row"><span class="time">'+(s.time||'').slice(11,19)+'</span><span class="brief">'+esc(brief)+'</span></div>';
    }
    gid('status-history').innerHTML=h||'<p style="color:#999">暂无数据</p>';
  });
}

function loadLogFiles(){
  fetch('/api/logs').then(r=>r.json()).then(d=>{
    var h='';
    if(!d.files||d.files.length==0){
      h='<p style="color:#999">暂无日志文件</p>';
    }else{
      for(var i=0;i<d.files.length;i++){
        var f=d.files[i];
        var isCurrent=f.name=='daq.log';
        h+='<div class="history-row">';
        h+='<span style="flex:1;font-size:12px">'+esc(f.name)+(isCurrent?' <span style="color:#27ae60;font-size:10px">当前</span>':'')+'</span>';
        h+='<span style="font-size:11px;color:#999;min-width:50px">'+f.size_kb+' KB</span>';
        h+='<span style="font-size:11px;color:#999;min-width:100px">'+f.mtime+'</span>';
        h+='<a href="/api/logs/'+encodeURIComponent(f.name)+'" class="btn btn-primary btn-sm" style="margin:0;text-decoration:none">下载</a>';
        h+='</div>';
      }
    }
    gid('log-files').innerHTML=h;
  });
}

function clearLogs(){
  if(!confirm('确认清空全部日志文件？此操作不可恢复。'))return;
  fetch('/api/logs/clear',{method:'POST'}).then(r=>r.json()).then(d=>{
    if(d.ok){
      alert('已清空 '+d.deleted.length+' 个日志文件');
      loadLogFiles();
      loadStatus();
    }else{
      alert('清空失败: '+d.error);
    }
  });
}

function loadDataFiles(){
  fetch('/api/datafiles').then(r=>r.json()).then(d=>{
    var h='';
    if(!d.files||d.files.length==0){
      h='<p style="color:#999">暂无数据文件 (开始采集后自动生成)</p>';
    }else{
      for(var i=0;i<d.files.length;i++){
        var f=d.files[i];
        h+='<div class="history-row">';
        h+='<span style="flex:1;font-size:12px">'+esc(f.name)+'</span>';
        h+='<span style="font-size:11px;color:#999;min-width:70px">'+f.size_kb+' KB</span>';
        h+='<span style="font-size:11px;color:#999;min-width:100px">'+f.mtime+'</span>';
        h+='<a href="/api/download/'+f.date+'" class="btn btn-primary btn-sm" style="margin:0;text-decoration:none">下载CSV</a>';
        h+='</div>';
      }
    }
    gid('data-files').innerHTML=h;
  });
}

function exportZip(){
  window.location.href='/api/export.zip';
}

function gid(id){return document.getElementById(id)}
function esc(s){return (s||'').replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}

setInterval(refreshLive,2000);
refreshLive();
// 日志页每10秒自动刷新 (仅当该tab激活时)
setInterval(function(){
  if(document.getElementById('tab-logs').classList.contains('active'))loadLogs();
},10000);
</script>
</body>
</html>"""


@app.route("/")
def index():
    return INDEX_HTML


@app.route("/api/live")
def api_live():
    voltages = shared_state.get("latest_voltages", [])
    cfg = shared_state.get("config") or {}
    ch_configs = cfg.get("channels", {})
    chans = []
    for i, v in enumerate(voltages):
        ch = ch_configs.get(str(i))
        if ch and ch.get("name"):
            name = ch.get("name", f"CH{i}")
            unit = ch.get("unit", "V")
            v_min = ch.get("sensor_v_min", 0)
            v_max = ch.get("sensor_v_max", 5)
            d_min = ch.get("sensor_display_min", 0)
            d_max = ch.get("sensor_display_max", 100)
            if v_max != v_min:
                display = d_min + (v - v_min) / (v_max - v_min) * (d_max - d_min)
            else:
                display = v
            chans.append({"ch": i, "name": name, "unit": unit, "value": display,
                          "voltage": v, "configured": True})
        else:
            chans.append({"ch": i, "name": f"CH{i}", "unit": "V", "value": v,
                          "voltage": v, "configured": False})
    return jsonify({
        "channels": chans,
        "gps": shared_state.get("latest_gps", {}),
        "obd": shared_state.get("latest_obd", []),
        "obd_online": shared_state.get("obd_online", False),
        "obd_enabled": shared_state.get("obd_enabled", False),
        "obd_protocol": shared_state.get("obd_protocol", ""),
        "adc_online": shared_state.get("adc_online", False),
    })


@app.route("/api/channels", methods=["GET", "POST"])
def api_channels():
    cfg = load_config()
    if request.method == "GET":
        return jsonify(cfg.get("channels", {}))
    data = request.get_json()
    if data is not None:
        cfg["channels"] = {}
        for ch_str, val in data.items():
            ch = default_channel_config()
            ch.update(val)
            cfg["channels"][ch_str] = ch
        save_config(cfg)
        shared_state["config"] = cfg  # 热更新内存配置, 供 main.py 主循环与实时页面读取
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "invalid request"})


@app.route("/api/obd_alarms", methods=["GET", "POST"])
def api_obd_alarms():
    """OBD 各数据项的告警上下限配置"""
    cfg = load_config()
    if request.method == "GET":
        pids = []
        try:
            from obd_reader import PID_SPECS
            pids = [{"key": s[1], "name": s[2], "unit": s[3]} for s in PID_SPECS]
        except Exception:
            pids = []
        return jsonify({"pids": pids, "alarms": (cfg.get("obd") or {}).get("alarms", {})})
    data = request.get_json()
    if data is not None:
        cfg.setdefault("obd", {})["alarms"] = data
        save_config(cfg)
        shared_state["config"] = cfg  # 热更新, main.py 主循环立即生效
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "invalid request"})


@app.route("/api/email", methods=["GET", "POST"])
def api_email():
    cfg = load_config()
    if request.method == "GET":
        e = dict(cfg.get("email", {}))
        # 不返回明文授权码, 仅告知是否已设置 (前端留空表示不修改)
        e["password_set"] = bool(e.get("password"))
        e["password"] = ""
        return jsonify(e)
    data = request.get_json()
    if data is not None:
        pw = data.pop("password", None)  # 空/缺省 = 不修改已存密钥
        data.pop("password_set", None)
        cfg["email"].update(data)
        if pw:  # 仅在填写了新授权码时覆盖
            cfg["email"]["password"] = pw
        save_config(cfg)
        shared_state["config"] = cfg  # 同步共享配置
        pusher = shared_state.get("email_pusher")
        if pusher:
            pusher.configure(cfg["email"])  # 热更新运行中的邮件推送器 (启用开关/间隔立即生效)
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "invalid request"})


@app.route("/api/email/test", methods=["POST"])
def api_email_test():
    """用当前表单填写值发送测试邮件，方便验证配置"""
    data = request.get_json() or {}
    try:
        from email_push import EmailPusher
        pw = data.get("password", "")
        if not pw:  # 表单留空时回退用已保存的授权码
            pw = load_config().get("email", {}).get("password", "")
        p = EmailPusher({
            "enabled": True,
            "smtp_server": data.get("smtp_server", ""),
            "smtp_port": data.get("smtp_port", 465),
            "sender": data.get("sender", ""),
            "password": pw,
            "receivers": data.get("receivers", []),
        })
        ok, msg = p.send_test()
        key = "msg" if ok else "error"
        return jsonify({"ok": ok, key: msg})
    except Exception as e:
        return jsonify({"ok": False, "error": f"发送异常: {e}"})


@app.route("/api/download/<date>")
def api_download(date):
    fname = Path(shared_state.get("storage_dir", ".")) / f"daq_{date}.csv"
    if not fname.exists():
        return "文件不存在", 404
    from flask import send_file
    return send_file(str(fname), as_attachment=True, download_name=f"daq_{date}.csv")


@app.route("/api/datafiles")
def api_datafiles():
    """列出原始数据CSV文件 (每0.1s全量)"""
    data_dir = Path(shared_state.get("storage_dir", "."))
    files = []
    if data_dir.exists():
        for f in sorted(data_dir.glob("daq_*.csv"), reverse=True):
            st = f.stat()
            files.append({
                "name": f.name,
                "date": f.stem.replace("daq_", ""),
                "size": st.st_size,
                "size_kb": round(st.st_size / 1024, 1),
                "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            })
    return jsonify({"files": files, "dir": str(data_dir)})


@app.route("/api/export.zip")
def api_export_zip():
    """打包全部原始数据CSV + 系统日志 + 配置 为一个ZIP"""
    import zipfile
    import tempfile
    from flask import send_file
    from logger import LOG_DIR

    data_dir = Path(shared_state.get("storage_dir", "."))

    # 写临时zip (磁盘流式, 大文件不占内存)
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    tmp.close()
    try:
        with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as z:
            n_data = n_log = 0
            for f in sorted(data_dir.glob("daq_*.csv")):
                z.write(str(f), arcname="data/" + f.name)
                n_data += 1
            log_dir = Path(LOG_DIR)
            if log_dir.exists():
                for f in sorted(log_dir.glob("daq.log*")):
                    z.write(str(f), arcname="logs/" + f.name)
                    n_log += 1
            if Path(CONFIG_FILE).exists():
                # 打包前剥离邮件授权码, 避免明文密钥随 ZIP 外泄
                try:
                    _cfg = load_config()
                    if isinstance(_cfg.get("email"), dict):
                        _cfg["email"]["password"] = ""
                    z.writestr("config.json",
                               json.dumps(_cfg, ensure_ascii=False, indent=2))
                except Exception:
                    z.write(str(CONFIG_FILE), arcname="config.json")
            z.writestr("README.txt", (
                "本压缩包内容:\n"
                f"- data/: 采集原始数据 CSV 共 {n_data} 个文件, 每0.1秒一行(10Hz)\n"
                f"- logs/: 系统运行日志共 {n_log} 个文件\n"
                "- config.json: 当前通道/邮件配置\n"
            ))
        resp = send_file(
            tmp.name, as_attachment=True,
            download_name="daq_export_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".zip",
            mimetype="application/zip",
        )

        @resp.call_on_close
        def _cleanup():
            try:
                os.unlink(tmp.name)
            except Exception:
                pass

        return resp
    except Exception:
        try:
            os.unlink(tmp.name)
        except Exception:
            pass
        raise


@app.route("/api/logs")
def api_logs():
    """列出所有日志文件"""
    from logger import LOG_DIR
    files = []
    log_dir = Path(LOG_DIR)
    if log_dir.exists():
        for f in sorted(log_dir.glob("daq.log*"), key=lambda x: x.name):
            stat = f.stat()
            files.append({
                "name": f.name,
                "size": stat.st_size,
                "size_kb": round(stat.st_size / 1024, 1),
                "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            })
    return jsonify({"files": files, "dir": str(log_dir)})


@app.route("/api/logs/status")
def api_logs_status():
    """解析最近N条STATUS日志，返回结构化数据"""
    from logger import LOG_DIR, LOG_FILE
    count = request.args.get("count", 30, type=int)
    lines = []
    # 读取当前日志文件 + 轮转文件
    log_files = sorted(LOG_DIR.glob("daq.log*"), key=lambda x: x.name)
    all_lines = []
    for lf in log_files:
        try:
            with open(lf, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "[STATUS]" in line:
                        all_lines.append(line.strip())
        except Exception:
            pass
    # 取最后 count 条
    all_lines = all_lines[-count:]
    for line in all_lines:
        parsed = _parse_status_line(line)
        if parsed:
            lines.append(parsed)
    return jsonify({"status_lines": lines, "count": len(lines)})


def _parse_status_line(line):
    """将STATUS日志行解析为dict"""
    result = {}
    # 提取时间戳
    ts_match = re.match(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", line)
    if ts_match:
        result["time"] = ts_match.group(1)
    # ADC: ch0=1.51V, ch1=... | 全局 min=0.951V max=2.048V
    adc_section = _extract_section(line, "ADC:", "GPS:", "OBD:", "系统:", "采集:", "邮件:")
    if adc_section:
        ch_vals = re.findall(r"ch(\d+)=([\d.]+)V", adc_section)
        result["adc_channels"] = [{"ch": int(c), "v": float(v)} for c, v in ch_vals]
        gmin = re.search(r"min=([\d.]+)V", adc_section)
        gmax = re.search(r"max=([\d.]+)V", adc_section)
        if gmin: result["adc_min"] = float(gmin.group(1))
        if gmax: result["adc_max"] = float(gmax.group(1))
    # GPS
    gps_section = _extract_section(line, "GPS:", "OBD:", "系统:", "采集:", "邮件:")
    if gps_section:
        coord = re.search(r"([\d.]+),([\d.]+)", gps_section)
        if coord:
            result["gps_lat"] = float(coord.group(1))
            result["gps_lon"] = float(coord.group(2))
        sat = re.search(r"sat=(\d+)", gps_section)
        fix = re.search(r"fix=(\d+)", gps_section)
        if sat: result["gps_sat"] = int(sat.group(1))
        if fix: result["gps_fix"] = int(fix.group(1))
    # OBD
    if "OBD:" in line:
        obd_section = _extract_section(line, "OBD:", "系统:", "采集:", "邮件:")
        if obd_section:
            result["obd_text"] = obd_section.strip()
    # 系统
    sys_section = _extract_section(line, "系统:", "采集:", "邮件:")
    if sys_section:
        cpu = re.search(r"CPU=(\d+)", sys_section)
        mem = re.search(r"内存=(\d+)%", sys_section)
        disk = re.search(r"磁盘=([\d.]+)G可用", sys_section)
        if cpu: result["cpu_temp"] = int(cpu.group(1))
        if mem: result["mem_pct"] = int(mem.group(1))
        if disk: result["disk_free"] = float(disk.group(1))
    # 采集
    coll_section = _extract_section(line, "采集:", "邮件:")
    if coll_section:
        pts = re.search(r"(\d+)点/(\d+)s", coll_section)
        rate = re.search(r"\((\d+\.?\d*)Hz", coll_section)
        ok = "达标" in coll_section
        if pts: result["coll_points"] = int(pts.group(1))
        if rate: result["coll_rate"] = float(rate.group(1))
        result["coll_ok"] = ok
    # 邮件
    mail_section = _extract_section(line, "邮件:")
    if mail_section:
        result["email_status"] = mail_section.strip()
    return result if len(result) > 1 else None


def _extract_section(line, *keys):
    """提取两个关键词之间的内容。不带参数则取从第一个key到末尾"""
    for i, k in enumerate(keys):
        idx = line.find(k)
        if idx < 0:
            continue
        start = idx + len(k)
        # 找下一个key作为结束
        end = len(line)
        for nk in keys[i + 1:]:
            nidx = line.find(nk, start)
            if nidx >= 0:
                end = nidx
                break
        return line[start:end].strip()
    return None


@app.route("/api/logs/<filename>")
def api_log_download(filename):
    """下载指定日志文件"""
    from logger import LOG_DIR
    fpath = Path(LOG_DIR) / filename
    if not fpath.exists() or ".." in filename:
        return "文件不存在", 404
    from flask import send_file
    return send_file(str(fpath), as_attachment=True, download_name=filename, mimetype="text/plain")


@app.route("/api/logs/clear", methods=["POST"])
def api_logs_clear():
    """清空日志: 删除轮转文件, 清空当前日志(经 handler 流归零, 避免截断产生空洞/NUL)"""
    import logging
    from logging.handlers import RotatingFileHandler
    from logger import LOG_DIR
    deleted = []
    try:
        # 清空当前文件: 通过运行中 handler 的 stream seek(0)+truncate, 保证后续写入从 0 开始
        lg = logging.getLogger("daq")
        truncated = False
        for h in lg.handlers:
            if isinstance(h, RotatingFileHandler) and getattr(h, "stream", None):
                h.acquire()
                try:
                    h.stream.seek(0)
                    h.stream.truncate(0)
                    h.stream.flush()
                finally:
                    h.release()
                truncated = True
                break
        if not truncated:
            # 独立运行(无运行中 handler)时直接截断
            cur = Path(LOG_DIR) / "daq.log"
            if cur.exists():
                with open(cur, "w"):
                    pass
        for f in sorted(LOG_DIR.glob("daq.log*")):
            if f.name == "daq.log":
                continue
            f.unlink()
            deleted.append(f.name)
        logging.getLogger("daq").info("用户手动清空日志")
        return jsonify({"ok": True, "deleted": deleted})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
