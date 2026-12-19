"""One cursor across linked time-axis panels, with click-to-pin support."""

from plotly.io import to_html
import streamlit.components.v1 as components


def root_axis(fig):
    axes = [(key, fig.layout[key]) for key in fig.layout
            if key.startswith("xaxis") and fig.layout[key].anchor]
    roots = {axis.matches or key.replace("axis", "") for key, axis in axes}
    if len(axes) > 1 and len(roots) == 1:
        return roots.pop()
    return None


def sync_crosshair(fig):
    root = root_axis(fig)
    if root:
        for trace in fig.data:
            if getattr(trace, "xaxis", None):
                trace.xaxis = root
        fig.update_layout(hoversubplots="axis", hovermode="x unified")
        # Native unified hover uses the same X; the overlay spans the gaps too.
        fig.update_xaxes(showspikes=False, rangeslider_visible=False)
    return fig


CROSSHAIR = r"""
(function () {
    const g = document.getElementById('{plot_id}');
    const line = document.createElement('div');
    line.className = 'linked-crosshair';
    Object.assign(line.style, {
        position:'absolute', borderLeft:'1.5px solid #a8e3f3',
        width:'0', pointerEvents:'none', display:'none', zIndex:'5'
    });
    g.style.position = 'relative';
    g.appendChild(line);
    let pin = null, current = null;
    function draw(point) {
        if (!point) { line.style.display='none'; return; }
        const layout = g._fullLayout;
        if (!layout) return;
        const x = point.axis || 'x';
        const axis = layout['xaxis'+x.slice(1)];
        const ys = Object.keys(layout).filter(k=>/^yaxis\d*$/.test(k))
                         .map(k=>layout[k]).filter(y=>Number.isFinite(y._offset)&&Number.isFinite(y._length));
        if (!axis || !ys.length) return;
        const px = axis.d2p(point.x) + axis._offset;
        const top = Math.min(...ys.map(y=>y._offset));
        const bottom = Math.max(...ys.map(y=>y._offset+y._length));
        if (!Number.isFinite(px) || px<axis._offset || px>axis._offset+axis._length) {
            line.style.display='none'; return;
        }
        Object.assign(line.style,{display:'block',left:px+'px',top:top+'px',height:(bottom-top)+'px'});
    }
    function pointOf(event) {
        const p = event && event.points && event.points.find(p=>p.x != null);
        if (!p) return null;
        return {x:p.x,axis:p.xaxis && p.xaxis._id || (g.data[p.curveNumber] || {}).xaxis || 'x'};
    }
    g.on('plotly_hover', event=>{ current=pointOf(event); if (!pin) draw(current); });
    g.on('plotly_unhover', ()=>{ current=null; if (!pin) draw(null); });
    g.on('plotly_click', event=>{
        const p=pointOf(event);
        if (!p) return;
        pin=pin && String(pin.x)===String(p.x) ? null : p;
        draw(pin || p);
    });
    g.on('plotly_doubleclick', ()=>{pin=null;current=null;draw(null);});
    g.on('plotly_relayout', ()=>draw(pin || current));
    window.addEventListener('resize', ()=>draw(pin || current));
})();
"""


def chart_html(fig, config=None):
    html=to_html(fig,include_plotlyjs=True,full_html=True,
                 config=config or {"displaylogo":False,"scrollZoom":False,"responsive":True},
                 post_script=CROSSHAIR)
    return html.replace("</head>","<style>body{margin:0;background:transparent}</style></head>",1)


def render_linked(fig, config):
    fig.update_xaxes(showspikes=False)
    height=int(fig.layout.height or 450)
    components.html(chart_html(fig,config),height=height+18,scrolling=False)
