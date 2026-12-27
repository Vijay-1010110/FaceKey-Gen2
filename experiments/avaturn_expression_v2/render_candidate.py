"""Render candidate facial poses for qualitative inspection, no camera."""
from pathlib import Path
import bpy
from mathutils import Vector

out=Path(__file__).resolve().parent/'candidate_render'
out.mkdir(parents=True,exist_ok=True)
scene=bpy.context.scene
scene.render.engine='BLENDER_EEVEE'
scene.eevee.taa_render_samples=16
scene.render.resolution_x=scene.render.resolution_y=700
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
if scene.world is None:scene.world=bpy.data.worlds.new('Review World')
scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value=.7
for name,loc,energy,size in [('Key',(-2,-3,4),350,4),('Fill',(2,-2,2),120,3)]:
    data=bpy.data.lights.new(name,'AREA');data.energy=energy;data.shape='DISK';data.size=size
    light=bpy.data.objects.new(name,data);scene.collection.objects.link(light);light.location=loc
    light.rotation_euler=(Vector((0,0,1.7))-light.location).to_track_quat('-Z','Y').to_euler()
poses={'neutral':{},'lip_only':{'lipSeparation':.6},
       'video_40s_approx':{'jawOpen':.003457, 'lipSeparation':.4388,
                           'mouthSmileLeft':1.0,'mouthSmileRight':1.0,
                           'eyeBlinkLeft':.2545,'eyeBlinkRight':.0756}}
for name,pose in poses.items():
    for ob in scene.objects:
        if ob.type=='MESH' and ob.data.shape_keys:
            for k in ob.data.shape_keys.key_blocks:
                if k.name!='Basis':k.value=pose.get(k.name,0)
    bpy.context.view_layer.update()
    scene.render.filepath=str(out/(name+'.png'))
    bpy.ops.render.render(write_still=True)
print('Candidate render output:',out)
