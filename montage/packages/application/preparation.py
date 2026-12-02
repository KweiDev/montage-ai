"""One deliberate image-model call turns garment photos into an approved flat base."""
import hashlib
import io
from threading import Thread

from PIL import Image,ImageOps
from montage.packages.ai_gateway.transport import GatewayError
from montage.packages.image_pipeline.composition import png_bytes,raster_base


class PreparationError(ValueError):
    def __init__(self,code,status=422):
        self.code,self.status=code,status
        super().__init__(code)


def preparation_prompt(two_views,has_back_photo):
    layout=("Produce ONE sheet with exactly two equally sized panels: LEFT=front and RIGHT=back, "
            "aligned to the same scale, hem baseline and garment centre." if two_views else
            "Produce exactly ONE front flat garment drawing centred on the page.")
    back=("Image 2 is the separate back photograph; use it for the back panel." if has_back_photo else
          "No back photograph is supplied. Infer a restrained back construction from the front; "
          "do not invent a back print, pocket or other conspicuous decoration.")
    return ("Turn the supplied whole-garment reference into a clean flat 2D children's clothing design base. "
            +layout+" Image 1 is the front reference. "+(back if two_views else "")+
            " Straighten the garment and make its left and right construction symmetric while preserving "
            "recognisable garment details, printed motifs, colours, seams and fabric appearance. "
            "Complete genuinely occluded garment edges conservatively. Remove the person, mannequin, "
            "hanger, background and any separate styling accessories (including bags and scarves); "
            "keep decorations physically attached to the garment. White background, thin clean outline, "
            "no headings, annotations, thumbnails or extra colourways. Front/back must describe the same garment: "
            "matching cuffs, sleeves, collar, hem and colour. Return only the complete image.")


def _normalise_panel(image):
    fitted=ImageOps.contain(image,(1024,1024),Image.Resampling.LANCZOS)
    panel=Image.new('RGB',(1024,1024),'white')
    panel.paste(fitted,((1024-fitted.width)//2,(1024-fitted.height)//2))
    return panel


class PreparationService:
    def __init__(self,design,generation,repository):
        self.design,self.generation,self.repo=design,generation,repository
        self.repo.recover()

    def _sources(self,task_id):
        task=self.design.get_task(task_id)
        base_id=task.get('base_asset_id')
        if not base_id:raise PreparationError('BASE_GARMENT_REQUIRED')
        front=self.design._base(base_id)
        back_id=task.get('back_base_asset_id')
        back=self.design._base(back_id) if back_id else None
        needs_ai=front['kind']=='garment' or (back and back['kind']=='garment')
        if not needs_ai:raise PreparationError('TEMPLATE_PREPARATION_NOT_REQUIRED',409)
        front_bytes,front_mime=self.design.base_asset(base_id)
        images=[raster_base(front_bytes,front_mime)]
        if back:
            back_bytes,back_mime=self.design.base_asset(back_id)
            images.append(raster_base(back_bytes,back_mime))
        marker=f"{base_id}|{back_id}|{task['view_mode']}".encode()
        source_hash=hashlib.sha256(marker+b''.join(images)).hexdigest()
        return task,images,source_hash

    def status(self,task_id):
        task=self.design.get_task(task_id)
        row=self.repo.latest(task_id)
        if not row:return {'status':'idle','accepted':bool(task.get('prepared_asset_id'))}
        try:current=self._sources(task_id)[2]
        except PreparationError:current=None
        stale=row['source_hash']!=current
        return {'preparation_id':row['preparation_id'],'status':row['status'],
                'error_code':row['error_code'],'accepted':bool(task.get('prepared_asset_id')) and not stale,
                'latest_accepted':bool(row['accepted_at']),
                'stale':stale,'has_result':bool(row['result_asset_id']),
                'inferred_back':task['view_mode']=='front_back' and not task.get('back_base_asset_id')}

    def start(self,task_id,provider_id,model_id):
        task,images,source_hash=self._sources(task_id)
        if self.repo.running(task_id):raise PreparationError('PREPARATION_BUSY',409)
        try:config=self.generation.require_config_role(provider_id,model_id,'prepare')
        except Exception as exc:
            if hasattr(exc,'code'):raise PreparationError(exc.code,getattr(exc,'status',409)) from exc
            raise
        try:key=self.generation.vault.get_password('Montage AI',provider_id)
        except Exception as exc:raise PreparationError('API_KEY_UNAVAILABLE',503) from exc
        if not key:raise PreparationError('API_KEY_REQUIRED',409)
        prompt=preparation_prompt(task['view_mode']=='front_back',len(images)>1)
        row=self.repo.create(task_id,provider_id,model_id,source_hash,prompt)
        Thread(target=self._run,args=(row['preparation_id'],config,key,prompt,images,
                                       task['view_mode']=='front_back'),daemon=True).start()
        return self.status(task_id)

    def _run(self,preparation_id,config,key,prompt,images,two_views):
        self.repo.mark_running(preparation_id)
        try:
            provider=config['endpoint_profile'] if config['provider_id']=='custom' else config['provider_id']
            raw=self.generation.gateway.generate(provider,config['model_id'],prompt,images,key,config['base_url'])
            with Image.open(io.BytesIO(raw)) as source:
                image=ImageOps.exif_transpose(source).convert('RGB')
            if two_views:
                middle=image.width//2
                if middle<64 or image.width-middle<64:raise ValueError('TWO_VIEW_RESULT_INVALID')
                front=_normalise_panel(image.crop((0,0,middle,image.height)))
                back=_normalise_panel(image.crop((middle,0,image.width,image.height)))
                sheet=Image.new('RGB',(2048,1024),'white');sheet.paste(front,(0,0));sheet.paste(back,(1024,0))
            else:sheet=_normalise_panel(image)
            self.repo.finish(preparation_id,png_bytes(sheet))
        except GatewayError as exc:self.repo.finish(preparation_id,error_code=exc.diagnostic_code)
        except Exception:self.repo.finish(preparation_id,error_code='PREPARATION_FAILED')

    def result(self,preparation_id,view=None):
        row=self.repo.get(preparation_id)
        if not row or not row['result_asset_id']:raise PreparationError('PREPARATION_RESULT_NOT_FOUND',404)
        content=self.repo.files.resolve(row['relative_path']).read_bytes()
        if view is None:return content
        with Image.open(io.BytesIO(content)) as source:
            if view=='front':crop=source.crop((0,0,1024,1024))
            elif view=='back' and source.width>=2048:crop=source.crop((1024,0,2048,1024))
            else:raise PreparationError('PREPARATION_VIEW_UNAVAILABLE',404)
            return png_bytes(crop)

    def accepted_view(self,task_id,view):
        asset=self.repo.accepted(task_id)
        if not asset:raise PreparationError('PREPARATION_NOT_ACCEPTED',409)
        with Image.open(self.repo.files.resolve(asset['relative_path'])) as source:
            if view=='front':crop=source.crop((0,0,1024,1024))
            elif view=='back' and source.width>=2048:crop=source.crop((1024,0,2048,1024))
            else:raise PreparationError('PREPARATION_VIEW_UNAVAILABLE',404)
            return png_bytes(crop)

    def accept(self,task_id,preparation_id):
        _,_,current_hash=self._sources(task_id)
        row=self.repo.get(preparation_id)
        if not row or row['task_id']!=task_id:raise PreparationError('PREPARATION_RESULT_NOT_FOUND',404)
        if not self.repo.accept(preparation_id,current_hash):raise PreparationError('PREPARATION_STALE',409)
        return self.status(task_id)
