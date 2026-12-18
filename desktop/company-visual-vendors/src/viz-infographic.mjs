import { Infographic } from '@antv/infographic';

const clean = (value, max) => typeof value === 'string' || typeof value === 'number'
  ? String(value).replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0,max) : '';

export async function mount(container, dto) {
  const items = (Array.isArray(dto?.items) ? dto.items : []).slice(0,8).map(item => ({
    label: clean(item?.label,60),
    desc: clean(item?.value,72),
  })).filter(item=>item.label);
  if (!items.length) throw new Error('no_infographic_data');
  const host = document.createElement('div');
  const width = Math.max(240, Math.min(880,container.clientWidth || 320));
  host.style.width = '100%';
  host.style.maxWidth = width + 'px';
  host.style.height = Math.max(224,items.length * 64 + 86) + 'px';
  container.append(host);
  const graphic = new Infographic({
    container: host, width, height: parseInt(host.style.height,10), editable:false,
    template: 'list-column-simple-vertical-arrow',
    data: {title:clean(dto?.title,100),desc:clean(dto?.description,120),items},
    themeConfig:{base:{text:{'font-family':'system-ui, sans-serif'}}},
  });
  const destroy = () => {graphic.destroy();host.remove();};
  try {graphic.render();if(!host.querySelector('svg'))throw new Error('infographic_render_failed');} catch(error){destroy();throw error;}
  return {
    destroy,
    async export(format='svg'){
      if(!['svg','png'].includes(format))throw new Error('invalid_export');
      return graphic.toDataURL({type:format});
    },
  };
}
